"""Market-wide inputs, read by every model. The daily job rewrites RF_USD when the 10-year yield moves more than 10bp."""
# SET THIS FIRST: today's 10-year US Treasury yield from home.treasury.gov
RF_USD = 0.045
RF_USD_NOTE = ("PLACEHOLDER 4.50%: replace with the current 10Y UST par yield (home.treasury.gov) before using any value.")
ERP = 0.055
ERP_NOTE = ("ASSUMPTION: 5.5% long-run equity risk premium.")
