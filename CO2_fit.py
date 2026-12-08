import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from scipy.optimize import curve_fit

os.chdir(os.path.dirname(os.path.abspath(__file__)))
plt.rcParams.update({'font.size': 14})

#which day to look at
DAY = '2026-12-06'

#load the cleaned data and keep only trustworthy eCO2 readings
df = pd.read_csv('data_clean.csv', parse_dates = ['time'])
df = df[(df['device'] == 'roomA') & (df['gas_accuracy'] >= 1)]

#zoomed-in graph of one day, with a tick every hour
day = df[df['time'].dt.date == pd.Timestamp(DAY).date()]
fig, ax = plt.subplots(figsize = (12, 4))
ax.plot(day['time'], day['eCO2_ppm'], linewidth = 1)
ax.xaxis.set_major_locator(mdates.HourLocator())
ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
ax.set_ylabel('eCO₂ (ppm)')
ax.set_title(f'eCO₂ on {DAY}: find a steep drop')
plt.tight_layout()
plt.show()

#the drop to fit (fill in from the graph)
START = '2026-12-06 18:35'   # CHANGED
END   = '2026-12-06 23:55'   # CHANGED

#cut out just the drop
seg = df[(df['time'] >= START) & (df['time'] <= END)].copy()
seg['t_min'] = (seg['time'] - seg['time'].iloc[0]).dt.total_seconds() / 60
t = seg['t_min'].values
C = seg['eCO2_ppm'].values

#the first-order decay model, with the level it settles at (Css) found by the fit
def decay(t, C0, k, Css):                          # CHANGED: Css added
    return Css + (C0 - Css) * np.exp(-k * t)       # CHANGED: Css instead of C_OUT

#fit it: starting guesses for C0, k and Css
params, cov = curve_fit(decay, t, C, p0 = [C[0], 0.005, 450],
                        bounds = ([0, 0, 400], [10000, 1, 1500]))  # CHANGED: 3 guesses
C0, k, Css = params                                            # CHANGED: 3 answers
k_err = np.sqrt(np.diag(cov))[1]

#how good is the fit, and what does it mean
pred = decay(t, C0, k, Css)                         # CHANGED: Css added
r2 = 1 - np.sum((C - pred)**2) / np.sum((C - C.mean())**2)
ach = k * 60
half_life = np.log(2) / k

print(f'Rate constant k   = {k:.4f} ± {k_err:.4f} per minute')
print(f'Steady level Css  = {Css:.0f} ppm')         # NEW
print(f'Air changes/hour  = {ach:.2f}')
print(f'Half-life         = {half_life:.1f} minutes')
print(f'R²                = {r2:.3f}')

#plot the data with the fitted curve on top
fig, ax = plt.subplots(figsize = (10, 5.5))
ax.scatter(seg['t_min'], C, s = 8, label = 'measured eCO₂')
ax.plot(t, pred, color = 'red', linewidth = 2,
        label = f'first-order fit: k = {k:.4f} min⁻¹, R² = {r2:.3f}')
ax.axhline(Css, color = 'grey', linestyle = '--', label = 'outdoor level (400 ppm, lower limit of fit)')
ax.set_xlabel('Minutes after the peak')
ax.set_ylabel('eCO₂ (ppm)')
ax.set_title('CO₂ decay with the window shut')
ax.legend()
plt.tight_layout()
plt.savefig('graph_co2_decay_fit.png', dpi = 150)
plt.show()

night = df[(df['time'] >= '2026-12-08 02:00') & (df['time'] <= '2026-12-08 06:00')]
print('Window open, asleep, 02:00-06:00: mean eCO2 =', round(night['eCO2_ppm'].mean()), 'ppm')

before = df[(df['time'] >= '2026-12-08 00:00') & (df['time'] < '2026-12-08 01:14')]
after  = df[(df['time'] >= '2026-12-08 02:00') & (df['time'] <= '2026-12-08 06:00')]

for name, part in [('Window shut, 00:00-01:14', before), ('Window open, 02:00-06:00', after)]:
    print(f"{name}: eCO2 {part['eCO2_ppm'].mean():.0f} ppm, "
          f"temp {part['temp_C'].mean():.1f} °C, humidity {part['humidity_pct'].mean():.0f} %")

labels = ['Window shut', 'Window open']
panels = [('eCO2_ppm', 'eCO₂ (ppm)'), ('temp_C', 'Temperature (°C)'), ('humidity_pct', 'Humidity (%)')]
limits = [1000, 25, 60]
colours = ['#D55E00', '#0072B2']   #colour-blind safe: vermillion and blue

fig, axes = plt.subplots(1, 3, figsize = (12, 4.5))
for ax, (col, title), limit in zip(axes, panels, limits):
    values = [before[col].mean(), after[col].mean()]
    bars = ax.bar(labels, values, color = colours)
    for bar, v in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, v, f'{v:.0f}', ha = 'center', va = 'bottom')
        ax.axhline(limit, color = 'black', linestyle = '--', linewidth = 1)
    ax.set_title(title)
    ax.set_ylim(0, max(max(values), limit) * 1.2) 
fig.suptitle('Opening the window: better air, but a colder room')
plt.tight_layout()
plt.savefig('graph_window_tradeoff.png', dpi = 150)
plt.show()