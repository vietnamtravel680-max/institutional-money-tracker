"""Refresh NAV-derived returns and the agreed fund ranking after ingestion."""
import os
from supabase import create_client

def main():
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    client = create_client(url, key)
    result = client.rpc("refresh_fund_returns_and_rankings").execute()
    print("Fund metrics and ranking refresh:", result.data)

if __name__ == "__main__":
    main()
