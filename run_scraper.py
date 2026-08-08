from Services.newsdata_service import run_newsdata_fetch
from Scraper.news_scraper import run_scraper as run_dcd_scraper

if __name__ == "__main__":
    print("Starting automated news scraping job...")
    
    # 1. Run your Data Center Dynamics website scraper from the Scraper folder
    try:
        print("Running Data Center Dynamics scraper...")
        run_dcd_scraper()
        print("DCD scraping completed successfully!")
    except Exception as e:
        print(f"DCD scraper encountered an error: {e}")

    # 2. Run your NewsData.io aggregator service
    try:
        print("Running NewsData.io aggregator fetch...")
        run_newsdata_fetch()
        print("NewsData scraping completed successfully!")
    except Exception as e:
        print(f"NewsData service encountered an error: {e}")

    print("All automated scraping tasks finished!")