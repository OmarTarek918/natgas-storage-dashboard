# US Natural Gas Storage Dashboard

An interactive dashboard that answers one question traders ask every Thursday:
**is the US natural gas market tight or loose, and how does Henry Hub price respond?**

> Live app: [natgas-storage-dashboard.streamlit.app](https://natgas-storage-dashboard-fbwprzekxydrmey3nsbb7e.streamlit.app/)
![Dashboard overview](screenshots/overview.png)

## What it shows

| Section | Purpose |
|---|---|
| **Summary cards** | Latest storage, weekly injection/withdrawal vs the 5-year average, deviation vs 5-year average and vs last year, front-month price |
| **Auto-generated read** | A short written interpretation that updates with every new data release |
| **Storage vs 5-year range** | The classic chart: current year against the 5-year min/max band and average, with last year overlaid |
| **Weekly injections/withdrawals** | Last 12 weeks vs the 5-year average change for the same week |
| **Storage vs price** | Scatter plot and regressions showing how price responds to storage surplus/deficit, split by period |
| **Price seasonality** | Average monthly price relative to each year's own average |

## Key findings

Storage deviation from the 5-year average is negatively related to price, as expected
(surplus = lower price, deficit = higher price). But the strength of the relationship is not stable:

| Period | Coefficient (USD per +1% surplus) | R² |
|---|---|---|
| Full sample (2015-2026) | -0.039 | 0.18 |
| 2015-2019 | -0.011 | 0.16 |
| 2020-2026 | -0.105 | 0.52 |

- Price sensitivity to storage roughly **10x'd after 2020**, and storage now explains about
  half of price variation instead of about 16%. A plausible explanation is the growth of LNG
  exports, which reduced the system's margin for error, so deficits are priced more aggressively.
  This is a hypothesis; the dashboard does not test it directly.
- The post-2020 period includes the 2021-2022 energy crisis, which may inflate the effect.
- Even in the best period, storage leaves roughly half of the price variation unexplained
  (weather, production, exports, geopolitics).

_Figures are from the data available when this README was written; the live dashboard recomputes them._

## Data

| Data | Source | Notes |
|---|---|---|
| Weekly Lower-48 working gas in storage (Bcf) | [EIA Open Data](https://www.eia.gov/opendata/) | Free API key required |
| Henry Hub price | Yahoo Finance `NG=F` | Front-month futures, continuous series |

## Method

1. **5-year average and range:** for each week of the year, the mean, min and max of the 5 full
   years before the current year.
2. **Deviation:** `(storage - 5yr avg) / 5yr avg * 100`, computed for every year from 2015 using
   the 5 years that precede it (so each year is judged fairly against its own history).
3. **Alignment:** weekly storage dates are matched to the latest available daily price on or
   before that date (`pandas.merge_asof`).
4. **Regression:** OLS of price level on storage deviation, with HAC (Newey-West, 4 lags)
   standard errors to account for autocorrelation.

## Limitations

- `NG=F` is a continuous front-month series and has small jumps at contract rolls.
- Prices and storage deviations are autocorrelated; HAC errors reduce but do not remove the
  resulting overconfidence in significance tests.
- The model uses price **levels**. A more rigorous approach would regress weekly price
  **changes** on storage **surprises** (actual vs market expectations).
- Weather, production, LNG feedgas and geopolitical shocks are not modelled.
- This is an analytical project, not a trading signal or forecast.

## Run locally

```bash
git clone https://github.com/<your-username>/<repo-name>.git
cd <repo-name>
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Provide your free EIA API key in one of three ways:

1. Environment variable: `EIA_API_KEY`
2. File `.streamlit/secrets.toml` containing `EIA_API_KEY = "your_key"` (this file is git-ignored)
3. Paste it in the sidebar when the app opens

## Roadmap

- [ ] Add weather data (NOAA HDD/CDD) to explain injection/withdrawal surprises
- [ ] Add LNG feedgas flows
- [ ] Model weekly price changes vs storage surprises
- [ ] Add a Power BI version of the dashboard

## Tech stack

Python, pandas, statsmodels, Plotly, Streamlit, yfinance, EIA Open Data API.
