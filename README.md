# Slow trend rotation bot

This paper trading entry rotates among NVDAX, QQQX, SPYX, and TSLAX using close-only
30/180 EMAs. A long bias requires the fast EMA above the slow EMA and a rising slow EMA
over 60 bars. Entries are selective: a pullback near the fast EMA after an above-EMA
close, or a 120-bar high with a 60-bar return above 0.60%. Each position uses about 24%
of equity, with a 10% cash reserve and no more than three positions.

Positions exit on a 0.45% trailing stop, EMA trend flip, 2% profit target, or a 360-bar
time stop. A 2.5% equity drawdown flattens holdings and pauses entries for 120 bars.
Orders use a 1% slippage bound and are generated deterministically from replay messages.
