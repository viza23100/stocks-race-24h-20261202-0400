# Slow trend rotation bot

This paper trading entry tracks close-only 30/180 EMAs for NVDAX, QQQX, SPYX, and TSLAX. A long bias requires the fast EMA above the slow EMA and the slow EMA rising across 60 bars. It buys a pullback near the fast EMA after the prior close was above it when 60-bar momentum is at least 0.48%, or a 120-bar high with a 60-bar return of at least 0.80%.

The bot holds at most two positions, sizes NVDAX at 40% of equity and TSLAX at 10% (other symbols at 25%), while preserving about 10% cash. It exits on a 0.60% trailing stop, EMA trend flip, 2.5% profit target, or a 360-bar time stop. A 2.5% equity drawdown flattens positions and pauses entries for 120 bars. Orders use a 1% slippage bound and are validated before sending. Replay decisions are deterministic.
