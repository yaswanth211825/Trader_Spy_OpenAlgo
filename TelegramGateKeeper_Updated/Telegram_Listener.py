#ignore this file better not use it , its just for my learning purpose
from dotenv import load_dotenv
import os
import asyncio
from telethon import TelegramClient,events
import logging
# from kiteconnect import KiteConnect

load_dotenv()  # reads .env from current working directory

api_id = os.getenv("TELEGRAM_API_ID")  # Remove quotes - os.getenv() returns string
api_hash = os.getenv("TELEGRAM_API_HASH")  # Remove quotes - os.getenv() returns string
phone = os.getenv("TELEGRAM_PHONE")  # Match the .env variable name
if api_id is None:
    raise ValueError("TELEGRAM_API_ID must be set in environment variables")
if api_hash is None:
    raise ValueError("TELEGRAM_API_HASH must be set in environment variables")

api_id_int = int(api_id)  # convert to int for TelegramClient
api_hash_str = str(api_hash)  # ensure it's a string
async def main():
    client =  TelegramClient('session_name', api_id_int, api_hash_str)
    await client.start()
    group = await client.get_entity('https://t.me/capstone_test_01')
    # https://t.me/capstone_test_01
    @client.on(events.NewMessage(chats = group))
    async def handler(event):
        message_text = event.message.text
        lowercase_text = message_text.lower()
        msg =""
        if "buy" in lowercase_text:
            print("Alert: Buy detected in message!")
            msg = "buy order sent, its a automated reply " + message_text
            await client.send_message(group, msg )
        if "sell" in lowercase_text:
            print("Alert: Sell detected in message!")
            msg = "sell order sent, its a automated reply " + message_text
            await client.send_message(group, msg )
    print("bot is running...")
   
    
    await client.send_message(group, "call sent" )
    await client.run_until_disconnected()
    return

asyncio.run(main())