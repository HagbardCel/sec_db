import os
import pandas as pd
from edgartools import Company, set_identity
from typing import Optional

# ==========================================
# CONFIGURATION
# ==========================================
# REPLACE with your actual name and email. 
# The SEC *will* block requests without a valid User-Agent.
identity = "FirstName LastName email@example.com"
set_identity(identity)

def get_key_metrics(ticker: str):
    """
    Fetches the latest 10-K for a ticker and extracts a simplified
    Income Statement DataFrame.
    """
    print(f"🐢 Fetching data for {ticker}...")
    
    try:
        # 1. Initialize Company
        company = Company(ticker)
        
        # 2. Get Financials (The 'smart' way using edgartools)
        # This automatically looks for the latest 10-K/10-Q XBRL data
        financials = company.get_financials()
        
        if not financials:
            print(f"❌ No financials found for {ticker}")
            return

        # 3. Extract Income Statement
        income_statement = financials.income_statement
        
        # 4. Convert to a clean DataFrame
        # 'map_to_standard' attempts to normalize tags (e.g. Revenue vs Sales)
        df = income_statement.to_dataframe()
        
        print(f"\n✅ {ticker} Income Statement (Latest 5 periods):")
        print("-" * 60)
        
        # Filter for just a few key rows to keep output clean
        # Note: The exact row names depend on the company's taxonomy, 
        # but edgartools tries to standardize index names.
        key_rows = ['Revenue', 'NetIncome', 'GrossProfit', 'OperatingIncome']
        
        # Check which keys actually exist in this specific filing
        available_keys = [k for k in key_rows if k in df.index]
        
        if available_keys:
            print(df.loc[available_keys].iloc[:, :5]) # Show first 5 columns (periods)
        else:
            print("⚠️ Could not find standard summary keys. Here is the raw head:")
            print(df.head())
            
        print("-" * 60)
        
    except Exception as e:
        print(f"🔥 Error processing {ticker}: {e}")

if __name__ == "__main__":
    # Test with a few known tech giants
    # AAPL usually has very standard XBRL tags
    get_key_metrics("AAPL")
    
    # MSFT sometimes uses different taxonomy structures
    get_key_metrics("MSFT")
