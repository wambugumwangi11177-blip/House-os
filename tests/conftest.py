import os

if os.path.exists("test_house.db"):
    os.remove("test_house.db")
os.environ.update(HOUSE_JOBS="0", DATABASE_URL="sqlite:///./test_house.db", SEED_DEMO="1", OWNER_PIN="1111", HELPER_PIN="2222",
                  TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="tok", TWILIO_FROM="+15550001111",
                  PUBLIC_URL="https://house.test", VAPID_PUBLIC_KEY="BPUB")
os.environ.pop("OPENROUTER_API_KEY", None)
