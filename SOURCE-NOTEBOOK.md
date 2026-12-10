# Source notebook

Only source: data.csv, four invented rows written for this app; not Census, BTS, or real operator data. Units are aggregate scheduled trips and aggregate trips deemed on time. January and February are fictional, with no specific year.

1. Reconcile totals by summing numerators and denominators for each month.
2. Divide counts for a trip-weighted rate. January 960/1100 = 87.27%; February 745/1100 = 67.73%; change before rounding = -19.55 percentage points.
3. For equal-weight rates, separately divide each corridor's counts, then average the resulting percentages: 75% to 80%. Each corridor improves five points. The Hub schedule share falls from 1000/1100 to 100/1100.
4. Illustrative Wilson ranges display what a hypothetical binomial sampling model would return: center (p+z²/(2n))/(1+z²/n), radius z×sqrt((p(1-p)+z²/(4n))/n)/(1+z²/n), z=1.95996398454. They are not sampling uncertainty on these complete invented counts, and dependence or clustering in real trip data would affect inference. No interval is presented for the equal-weight estimate.
5. The reversal is a composition example, not a causal explanation. No real operator, asset, or passenger is represented.
