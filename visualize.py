import os
import glob
import pandas as pd

def main():
    print("🔍 Scanning data directory for Polymarket parquet files...")
    files = glob.glob("data/*/*/*.parquet")
    
    if not files:
        print("❌ No parquet files found in data/ directory.")
        return
        
    print(f"✅ Found {len(files)} parquet files.\n")
    
    # Load the first file for visualization
    sample_file = files[0]
    print(f"📄 Loading sample file: {sample_file}")
    
    df = pd.read_parquet(sample_file)
    print(f"📊 Shape: {df.shape[0]} rows, {df.shape[1]} columns")
    
    # Show missing data summary
    print("\nMissing Data Summary:")
    print(df[['best_ask', 'best_bid', 'trade_price']].isna().sum())
    
    # Print the head
    print("\nData Preview (First 5 Rows):")
    cols = ['timestamp', 'best_ask', 'best_bid', 'trade_price', 'trade_size']
    existing_cols = [c for c in cols if c in df.columns]
    print(df[existing_cols].head())
    
    # Try to plot if matplotlib is installed
    try:
        import matplotlib.pyplot as plt
        print("\n📈 Matplotlib is installed! Generating a price chart...")
        
        # Convert timestamp to datetime
        df['datetime'] = pd.to_datetime(df['timestamp'], unit='s', errors='coerce')
        df = df.dropna(subset=['datetime', 'best_ask', 'best_bid'])
        
        if df.empty:
            print("No valid timestamps or price data to plot in this chunk.")
            return
            
        plt.figure(figsize=(10, 6))
        
        # Prices are usually strings or objects in parquet, so let's convert to float
        df['best_ask'] = pd.to_numeric(df['best_ask'], errors='coerce')
        df['best_bid'] = pd.to_numeric(df['best_bid'], errors='coerce')
        
        plt.plot(df['datetime'], df['best_ask'], label='Best Ask', color='red', alpha=0.7)
        plt.plot(df['datetime'], df['best_bid'], label='Best Bid', color='green', alpha=0.7)
        
        plt.title(f"Polymarket Spread: {df['market_slug'].iloc[0]}")
        plt.xlabel("Time")
        plt.ylabel("Price")
        plt.legend()
        plt.grid(True)
        plt.tight_layout()
        
        output_file = "price_chart.png"
        plt.savefig(output_file)
        print(f"🎉 Success! Chart saved as '{output_file}'. You can open it to see the price history.")
        
    except ImportError:
        print("\n💡 Tip: To generate a beautiful graphical chart of the orderbook, install matplotlib:")
        print("   pip3 install matplotlib")
        print("   Then run this script again!")

if __name__ == "__main__":
    main()
