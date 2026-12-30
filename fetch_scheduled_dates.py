"""Download the SCHEDULED end date (endDate) of every market in the 80-90c bucket.
The main dataset stores the realized close time, which is not known when you buy."""
import json, time, requests, pandas as pd
from concurrent.futures import ThreadPoolExecutor
ids = sorted(pd.read_csv("data_random/grid_snapshots.csv").query("price>=0.80 and price<0.90")["market_id"].unique().tolist())
print(len(ids), "markets", flush=True)
def get(mid):
    for _ in range(5):
        try:
            r = requests.get(f"https://gamma-api.polymarket.com/markets/{int(mid)}", timeout=20)
            if r.status_code == 200:
                x = r.json()
                return int(mid), {"endDate": x.get("endDate"), "closedTime": x.get("closedTime"), "umaEndDate": x.get("umaEndDate")}
        except Exception:
            pass
        time.sleep(1.5)
    return int(mid), None
with ThreadPoolExecutor(6) as ex:
    res = dict(ex.map(get, ids))
ok = {k: v for k, v in res.items() if v}
json.dump(ok, open("data_random/scheduled_end_dates.json", "w"))
print("done", len(ok), "of", len(ids), flush=True)
