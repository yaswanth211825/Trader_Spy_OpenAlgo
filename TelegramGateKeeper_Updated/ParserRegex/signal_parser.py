import re
import hashlib
from dataclasses import dataclass, field
from typing import Optional, List, Tuple


@dataclass
class TradingSignal:
    action: str  # BUY or SELL
    instrument: str
    strike: str
    option_type: str
    entry_price: Optional[Tuple[float, float]] = None
    stoploss: Optional[float] = None
    targets: List[float] = field(default_factory=list)
    expiry: Optional[str] = None
    event_type: str = "NEW"  # NEW | REENTRY | UPDATE (future)
    signal_hash: str = ""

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


class SignalParser:
    # Patterns - Enhanced for robust parsing
    INSTRUMENT_PATTERN = re.compile(r"\b(SENSEX|NIFTY(?:50)?|BANKNIFTY|BNF|NF)\b", re.IGNORECASE)
    STRIKE_PATTERN = re.compile(r"(\d{4,6})(?:[, ]*)?(CE|PE|CALL|PUT)\b", re.IGNORECASE)
    PRICE_RANGE_PATTERN = re.compile(
        r"(?:PRICE|ENTRY|@|AT)?\s*\:?\s*(\d+(?:\.\d+)?)\s*(?:-|–|TO|THROUGH|BETWEEN)\s*(\d+(?:\.\d+)?)",
        re.IGNORECASE,
    )
    PRICE_SINGLE_PATTERN = re.compile(r"(?:PRICE|@|AT)\s*\:?\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
    # Enhanced stoploss pattern to support @, :, "at" separators
    STOPLOSS_PATTERN = re.compile(
        r"\b(?:STOP\s*LOSS|STOPLOSS|SL)\s*(?:[@:]|AT)?\s*(\d+(?:\.\d+)?)",
        re.IGNORECASE,
    )
    # Enhanced target pattern to support emoji, T1/T2/T3, and multiple formats
    # Capture numbers but stop before date patterns or newlines
    TARGET_PATTERN = re.compile(
        r"(?:TARGETS?|TGT|T\d)\s*[:@\-]?\s*((?:\d+(?:\.\d+)?[\s,\/\-]*)+)",
        re.IGNORECASE,
    )
    # Additional pattern for verbose/conversational target formats
    # Matches: "targets are 180, 200 and 220" or "target is 180"
    TARGET_VERBOSE_PATTERN = re.compile(
        r"(?:TARGETS?\s+(?:ARE|IS))\s*((?:\d+(?:\.\d+)?[\s,\/\-]*(?:AND|,)*\s*)+)",
        re.IGNORECASE,
    )
    # Enhanced expiry pattern to handle both "6th Nov EXPIRY" and "EXPIRY 6th Nov" with optional year
    EXPIRY_PATTERN_STRICT = re.compile(
        r"(?:(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+(?:\s+\d{4})?)\s*EXPIRY|EXPIRY\s*(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+(?:\s+\d{4})?))",
        re.IGNORECASE,
    )
    # Ignore phrases (case-insensitive)
    IGNORE_PATTERN = re.compile(r"ORDER\s+ACTIVATED|PREMIUM\s+SERVICE|TARGET(?:\s*\d+)?\s*DONE", re.IGNORECASE)
    REENTRY_PATTERN = re.compile(r"\b(RE\s*[- ]?ENTRY|RE\s*[- ]?ENTER|REBUY|RE\s*BUY|ADD\s+MORE)\b", re.IGNORECASE)

    @staticmethod
    def _clean(msg: str) -> str:
        # Replace Unicode en-dash with ASCII hyphen
        msg = msg.replace("–", "-")
        # Remove commas from numbers (Indian formatting: 24,000 or 45,00,000)
        # This must be done before other cleaning to preserve number parsing
        msg = re.sub(r'(\d),(\d)', r'\1\2', msg)  # Replace comma between digits
        # Remove emojis/non-ascii and normalize whitespace
        msg = re.sub(r"[^\x00-\x7F]+", " ", msg)
        return " ".join(msg.split()).strip()

    @staticmethod
    def _extract_numbers(s: str) -> List[float]:
        return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]

    @staticmethod
    def _make_hash(signal: TradingSignal) -> str:
        # Deduplication is based on core trading parameters INCLUDING expiry
        # Same strike/price but different expiry = different contract = different signal
        # Normalize all values to ensure consistent hashing
        parts = [
            signal.instrument.upper() if signal.instrument else "",
            signal.strike or "",
            signal.option_type.upper() if signal.option_type else "",
            str(signal.entry_price) if signal.entry_price else "None",
            str(signal.stoploss) if signal.stoploss is not None else "None",
            str(sorted(signal.targets)) if signal.targets else "[]",
            signal.expiry or "",  # Include expiry in hash - different expiry = different contract
        ]
        # Re-entry should be treated as a fresh actionable event even with same levels
        if signal.event_type == "REENTRY":
            parts.append("REENTRY")
        key = '|'.join(parts)
        return hashlib.md5(key.encode()).hexdigest()

    def parse(self, raw: str) -> Optional[TradingSignal]:
        if not raw:
            return None
        
        # Extract emoji targets BEFORE cleaning (since cleaning removes emojis)
        emoji_targets = []
        emoji_target_match = re.search(r"🎯\s*((?:\d+(?:\.\d+)?[\s,\/\-]*)+)", raw)
        if emoji_target_match:
            emoji_nums = self._extract_numbers(emoji_target_match.group(1))
            # Apply filtering for realistic target values (>= 50)
            emoji_targets = [n for n in emoji_nums if n >= 50 or n == 0]
        
        text = self._clean(raw)

        # Ignore noisy non-signal messages
        if self.IGNORE_PATTERN.search(text):
            return None

        up = text.upper()

        # Action: default BUY unless SELL/SHORT present; BUY if BUY/LONG present
        action = "BUY"
        if re.search(r"\b(SELL|SHORT)\b", up):
            action = "SELL"
        elif re.search(r"\b(BUY|LONG)\b", up):
            action = "BUY"

        # Re-entry detection
        event_type = "REENTRY" if self.REENTRY_PATTERN.search(text) else "NEW"

        inst_m = self.INSTRUMENT_PATTERN.search(up)
        if not inst_m:
            return None
        instrument = inst_m.group(1).upper()
        # Normalize instrument aliases
        if instrument in ("BNF", "BANKNIFTY"):
            instrument = "BANKNIFTY"
        elif instrument in ("NF", "NIFTY", "NIFTY50"):
            instrument = "NIFTY"
        elif instrument == "SENSEX":
            instrument = "SENSEX"

        strike_m = self.STRIKE_PATTERN.search(up)
        if not strike_m:
            # sometimes strike appears without CE/PE, try to find 5-digit numbers nearby
            nums = re.findall(r"\b(\d{4,6})\b", up)
            if not nums:
                return None
            strike = nums[0]
            option_type = ''
        else:
            strike = strike_m.group(1)
            ot = strike_m.group(2).upper()
            option_type = 'CE' if ot.startswith('C') else 'PE' if ot.startswith('P') else ot

        signal = TradingSignal(action=action, instrument=instrument, strike=strike, option_type=option_type, event_type=event_type)

        # price range
        pr = self.PRICE_RANGE_PATTERN.search(up)
        if pr:
            signal.entry_price = (float(pr.group(1)), float(pr.group(2)))
        else:
            ps = self.PRICE_SINGLE_PATTERN.search(up)
            if ps:
                val = float(ps.group(1))
                signal.entry_price = (val, val)

        # stoploss
        sl = self.STOPLOSS_PATTERN.search(up)
        if sl:
            signal.stoploss = float(sl.group(1))

        # targets - enhanced to find all target matches and deduplicate
        tgs = self.TARGET_PATTERN.findall(up)
        all_target_nums = []
        if tgs:
            for tg in tgs:
                extracted = self._extract_numbers(tg)
                # Filter out single/double digit numbers that look like dates (1-31)
                # by checking if they appear alone or would be unrealistic targets
                filtered = [n for n in extracted if n >= 50 or n == 0]  # Keep targets >= 50 or 0
                all_target_nums.extend(filtered)
        
        # Also try verbose pattern: "targets are X, Y and Z"
        verbose_tgs = self.TARGET_VERBOSE_PATTERN.findall(up)
        if verbose_tgs:
            for tg in verbose_tgs:
                extracted = self._extract_numbers(tg)
                filtered = [n for n in extracted if n >= 50 or n == 0]
                all_target_nums.extend(filtered)
        
        # Merge with emoji targets extracted before cleaning
        if emoji_targets:
            all_target_nums.extend(emoji_targets)
        
        # Remove duplicates and sort
        if all_target_nums:
            signal.targets = sorted(set(all_target_nums))

        # expiry - handle both "6th Nov EXPIRY" and "EXPIRY 6th Nov" formats
        # expiry (preserve original case for day suffix)
        ex = self.EXPIRY_PATTERN_STRICT.search(text)
        if ex:
            # Pattern has two capture groups - one for "date EXPIRY", one for "EXPIRY date"
            signal.expiry = (ex.group(1) or ex.group(2)).strip()
        else:
            # Default when not specified: calculate nearest expiry based on instrument
            # Nifty variants (NIFTY, BANKNIFTY) → Tuesday expiry
            # Sensex variants (SENSEX) → Thursday expiry
            import datetime
            today = datetime.date.today()
            weekday = today.weekday()  # Monday=0, Tuesday=1, ..., Sunday=6
            
            # Determine expiry day based on instrument
            if instrument in ("NIFTY", "BANKNIFTY"):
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
            
            # Format as '6th NOVEMBER' etc.
            day = expiry_date.day
            month = expiry_date.strftime('%B').upper()
            # Add ordinal suffix
            if 4 <= day <= 20 or 24 <= day <= 30:
                suffix = 'th'
            else:
                suffix = ['st', 'nd', 'rd'][day % 10 - 1]
            signal.expiry = f"{day}{suffix} {month}"

        # finalize hash
        signal.signal_hash = self._make_hash(signal)

        # --- VALIDATION: Check for required fields ---
        missing = []
        if signal.stoploss is None:
            missing.append("stoploss")
        if not signal.targets:
            missing.append("target")
        if not signal.option_type:
            missing.append("option type (CE/PE)")

        if missing:
            print(f"Signal inaccurate ({'/'.join(missing)} missing)")
            return None

        return signal
