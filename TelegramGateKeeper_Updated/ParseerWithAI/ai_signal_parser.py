"""
AI-Powered Signal Parser using Google Gemini
Replaces regex-based parsing with LLM for robust signal extraction
"""
import os
import re
import hashlib
import time
from dataclasses import dataclass, field
from typing import Optional, List, Tuple
import google.generativeai as genai
import json
import logging

@dataclass
class TradingSignal:
    action: str  # BUY or SELL
    instrument: str  # NIFTY, BANKNIFTY, SENSEX (full names, no abbreviations)
    strike: str
    option_type: str  # CE or PE
    entry_price: Optional[Tuple[float, float]] = None
    stoploss: Optional[float] = None
    targets: List[float] = field(default_factory=list)
    expiry: Optional[str] = None
    event_type: str = "NEW"  # NEW | REENTRY
    signal_hash: str = ""
    # Latency metrics (milliseconds)
    ai_latency_ms: Optional[float] = None

    def to_one_line(self) -> str:
        entry = f"Range {int(self.entry_price[0])} to {int(self.entry_price[1])}" if self.entry_price else "Market"
        sl = f"STOPLOSS {int(self.stoploss)}" if self.stoploss is not None else ""
        targets = "/".join(str(int(t)) for t in self.targets) if self.targets else ""
        prefix = "RE-ENTRY " if self.event_type == "REENTRY" else ""
        parts = [f"{prefix}{self.action}", self.instrument, f"{self.strike}{self.option_type}", entry]
        if sl:
            parts.append(sl)
        if targets:
            parts.append(f"TARGETS {targets}")
        if self.expiry:
            parts.append(f"EXPIRY {self.expiry}")
        return " ".join(p for p in parts if p).strip()


class AISignalParser:
    """
    AI-powered signal parser using Google Gemini API
    - Pre-filters messages with regex to avoid unnecessary API calls
    - Uses prompt engineering to extract structured trading signals
    - Validates required fields (stoploss, targets)
    - Calculates expiry dates automatically
    """
    
    # Quick regex filter to identify potential trading signals
    # Only messages matching this get sent to the LLM
    SIGNAL_FILTER = re.compile(
        r'\b(buy|sell|long|short|nifty|banknifty|sensex|bnf|nf|ce|pe|call|put|stoploss|sl|target|tgt)\b',
        re.IGNORECASE
    )
    
    # Re-entry detection pattern
    REENTRY_PATTERN = re.compile(
        r'\b(RE\s*[- ]?ENTRY|RE\s*[- ]?ENTER|REBUY|RE\s*BUY|ADD\s+MORE)\b',
        re.IGNORECASE
    )
    
    def __init__(self, api_key: str):
        """Initialize Gemini API with the provided key"""
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-2.5-flash')
        logging.info("✅ AI Signal Parser initialized with Gemini API")
    
    def should_process(self, message: str) -> bool:
        """
        Quick pre-filter using regex to avoid unnecessary LLM calls.
        Only sends messages that look like trading signals to the AI.
        """
        return bool(self.SIGNAL_FILTER.search(message))
    
    def _make_hash(self, signal: TradingSignal) -> str:
        """Generate unique hash for deduplication
        
        Includes expiry because same strike/price but different expiry 
        represents a different contract and should not be deduped.
        """
        parts = [
            signal.instrument,
            signal.strike,
            signal.option_type,
            str(signal.entry_price) if signal.entry_price else "None",
            str(signal.stoploss) if signal.stoploss is not None else "None",
            str(sorted(signal.targets)) if signal.targets else "[]",
            signal.expiry or "",  # Include expiry - different expiry = different contract
        ]
        if signal.event_type == "REENTRY":
            parts.append("REENTRY")
        key = '|'.join(parts)
        return hashlib.md5(key.encode()).hexdigest()
    
    def _calculate_expiry(self, instrument: str) -> str:
        """
        Calculate THIS WEEK's expiry date for the instrument.
        
        Expiry days by instrument:
        - NIFTY, BANKNIFTY: Tuesday
        - SENSEX: Thursday
        
        If today is the expiry day, returns today's date.
        Otherwise, returns the nearest upcoming expiry.
        """
        import datetime
        today = datetime.date.today()
        weekday = today.weekday()  # Monday=0, Tuesday=1, ..., Sunday=6
        
        # Determine expiry day based on instrument
        if instrument.upper() in ("NIFTY", "BANKNIFTY"):
            # Tuesday expiry (weekday 1)
            target_weekday = 1
        else:  # SENSEX and others
            # Thursday expiry (weekday 3)
            target_weekday = 3
        
        # Calculate days until target weekday
        if weekday <= target_weekday:
            # Target day is this week (including today if today is expiry)
            days_until_expiry = target_weekday - weekday
        else:
            # Target day is next week
            days_until_expiry = (7 - weekday) + target_weekday
        
        expiry_date = today + datetime.timedelta(days=days_until_expiry)
        
        # Format as '7th NOVEMBER'
        day = expiry_date.day
        month = expiry_date.strftime('%B').upper()
        
        # Add ordinal suffix
        if 4 <= day <= 20 or 24 <= day <= 30:
            suffix = 'th'
        else:
            suffix = ['st', 'nd', 'rd'][day % 10 - 1]
        
        return f"{day}{suffix} {month}"
    
    def parse(self, raw_message: str) -> Optional[TradingSignal]:
        """
        Parse trading signal using AI with robust prompt engineering.
        Returns None if:
        - Message doesn't look like a trading signal
        - AI couldn't extract required fields
        - Required fields (stoploss, targets) are missing
        """
        # Quick filter: skip if doesn't look like a trading signal
        if not self.should_process(raw_message):
            logging.debug("Message filtered out by pre-check (not a trading signal)")
            return None
        
        # Detect re-entry
        event_type = "REENTRY" if self.REENTRY_PATTERN.search(raw_message) else "NEW"
        
        # Prepare the prompt for Gemini
        prompt = f"""You are a trading signal parser. Extract structured information from the trading message below.

STRICT RULES:
1. Instrument: Must be one of NIFTY, BANKNIFTY, or SENSEX (full names only, convert NF→NIFTY, BNF→BANKNIFTY)
2. Strike: A 4-6 digit number (e.g., 25600, 83000, 46000)
3. Option Type: Either CE (call) or PE (put)
4. Action: BUY or SELL (default to BUY if not specified)
5. Entry Price: Can be a range (e.g., 350-360) or single value (e.g., 350)
6. Stoploss: REQUIRED - the stop loss price (look for STOPLOSS, SL, STOP LOSS keywords)
7. Targets: REQUIRED - list of target prices (look for TARGETS, TGT, TARGET, T1, T2, emoji 🎯)
8. Expiry: Date in format "7th NOVEMBER" (if not present, leave as null)

OUTPUT FORMAT (JSON only, no explanation):
{{
  "instrument": "NIFTY|BANKNIFTY|SENSEX",
  "strike": "25600",
  "option_type": "CE|PE",
  "action": "BUY|SELL",
  "entry_low": 350,
  "entry_high": 360,
  "stoploss": 345,
  "targets": [390, 450, 574],
  "expiry": "7th NOVEMBER"
}}

If ANY required field is missing or unclear, return: {{"error": "missing_field", "missing": "field_name"}}

Trading Message:
{raw_message}

JSON Response:"""
        
        try:
            # Call Gemini API and measure latency to receive model text
            api_t0 = time.perf_counter()
            response = self.model.generate_content(prompt)
            api_ms = (time.perf_counter() - api_t0) * 1000.0
            response_text = response.text.strip()
            
            # Extract JSON from response (may have markdown code blocks)
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0].strip()
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0].strip()
            
            # Parse JSON response
            data = json.loads(response_text)
            
            # Check for error response
            if "error" in data:
                missing = data.get("missing", "unknown")
                logging.warning(f"❌ AI parsing failed - missing: {missing}")
                print(f"❌ PARSING FAILED ({missing} missing)")
                return None
            
            # Validate required fields
            required = ["instrument", "strike", "option_type", "stoploss", "targets"]
            missing_fields = [f for f in required if not data.get(f)]
            if missing_fields:
                logging.warning(f"❌ AI response missing required fields: {missing_fields}")
                print(f"❌ PARSING FAILED ({'/'.join(missing_fields)} missing)")
                return None
            
            # Normalize instrument name
            instrument = data["instrument"].upper()
            if instrument not in ["NIFTY", "BANKNIFTY", "SENSEX"]:
                logging.warning(f"Invalid instrument: {instrument}")
                return None
            
            # Build entry price tuple
            entry_low = data.get("entry_low")
            entry_high = data.get("entry_high", entry_low)
            entry_price = (float(entry_low), float(entry_high)) if entry_low else None
            
            # Parse targets
            targets = [float(t) for t in data["targets"]] if data.get("targets") else []
            
            # Calculate expiry if not provided
            expiry = data.get("expiry")
            if not expiry or expiry.lower() in ["null", "none", ""]:
                expiry = self._calculate_expiry(instrument)
            
            # Create signal object
            signal = TradingSignal(
                action=data.get("action", "BUY").upper(),
                instrument=instrument,
                strike=str(data["strike"]),
                option_type=data["option_type"].upper(),
                entry_price=entry_price,
                stoploss=float(data["stoploss"]),
                targets=targets,
                expiry=expiry,
                event_type=event_type,
                ai_latency_ms=api_ms
            )
            
            # Generate hash for deduplication
            signal.signal_hash = self._make_hash(signal)
            
            logging.info(f"✅ AI parsed signal: {signal.to_one_line()}")
            try:
                # Print a concise latency message to console
                print(f"⏱️ AI latency: {api_ms:.0f} ms")
            except Exception:
                pass
            return signal
            
        except json.JSONDecodeError as e:
            logging.error(f"AI returned invalid JSON: {e}")
            logging.error(f"Response: {response_text}")
            return None
        except Exception as e:
            logging.error(f"Error during AI parsing: {e}")
            return None