import os
from dotenv import dotenv_values

key = "KCMS_ALLOW_BROADCASTER_SLOT_TEST"
values = dotenv_values(".env")

print("Value in .env:", values.get(key, "NOT FOUND"))
print("Value available to Python:", os.getenv(key, "NOT FOUND"))
