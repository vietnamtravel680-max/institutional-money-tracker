from datetime import datetime, timezone

def main():
    print('Institutional Money Tracker pipeline scaffold')
    print('UTC:', datetime.now(timezone.utc).isoformat())
    print('No official source adapter configured. No data has been fabricated or published.')

if __name__ == '__main__': main()
