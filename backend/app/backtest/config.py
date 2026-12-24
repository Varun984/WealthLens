"""Rules every backtest in the repo follows. Fixed before any result was looked at."""

import pandas as pd

# Models are fitted, and choices made, on data before this date. Only results after it are shown.
TEST_START = pd.Timestamp("2020-01-01")

# Cost per rupee traded: about 0.12% in tax and charges on delivery trades, the rest slippage.
COST = 0.002
