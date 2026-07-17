import time
from datetime import datetime

from Scraper.news_scraper import run_scraper

print("=" * 60)
print("🚀 DCD Monitoring Service Started")
print("=" * 60)

while True:

    try:

        current_time = datetime.now().strftime(
            "%d-%m-%Y %H:%M:%S"
        )

        print("\n" + "=" * 60)
        print(f"Checking DCD at {current_time}")
        print("=" * 60)

        run_scraper()

        next_check = datetime.now().strftime(
            "%H:%M:%S"
        )

        print("\n✅ Check Completed")
        print("⏳ Next Check In 20 Minutes")

        # 20 Minutes
        time.sleep(1200)

    except Exception as e:

        print("\n❌ Monitor Error")
        print(e)

        print("\nRetrying in 1 minute...")

        time.sleep(60)
