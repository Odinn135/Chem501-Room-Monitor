import os
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from scipy.optimize import curve_fit

#pull from the same folder its in so can used the pandas cleaned data
os.chdir(os.path.dirname(os.path.abspath(__file__)))
plt.rcParams.update({'font.size': 14})

#loads data, turns time back to dates and keeps my room with calibration levels above 0 for eCO2
df = pd.read_csv('data_clean.csv', parse_dates = ['time'])
df = df[(df['device'] == 'roomA') & (df['gas_accuracy'] >= 1)]

#cutting out the data i dont want (everything before decay i am measuring)
seg = df[(df['time'] >= '2026-12-06 18:35') & (df['time'] <= '2026-12-06 23:55')]
t = (seg['time'] - seg['time'].iloc[0]).dt.total_seconds() / 60
C = seg['eCO2_ppm']

#defines the first order decay model i want with (CO -Css) as extra stuffiness shrunk by the same fraction every minute (exp(-k*t))
def decay(t, C0, k, Css):
    return Css + (C0 - Css) * np.exp(-k * t)

#fitting the model to the data
params, cov = curve_fit(decay, t, C, p0 = [C.iloc[0], 0.005, 450], bounds = ([0, 0, 400], [10000, 1, 1500]))
C0, k, Css = params
k_err = np.sqrt(np.diag(cov))[1]

#check how good this has been fitted and give the results
pred = decay(t, C0, k, Css)
r2 = 1 - np.sum((C - pred)**2) / np.sum((C - C.mean())**2)
print('k =', round(k, 4), '±', round(k_err, 4), 'per minute')
print('Css =', round(Css), 'ppm')
print('Air changes per hour =', round(k * 60, 2))
print('Half-life =', round(np.log(2) / k), 'minutes')
print('R² =', round(r2, 3))

#give a lovely graph of teh data with lovelier curve on top
fig, ax = plt.subplots(figsize = (10, 5.5))
ax.scatter(t, C, s = 8, label = 'measured eCO₂')
ax.plot(t, pred, color = 'red', linewidth = 2, label = f'first-order fit: k = {k:.4f} min⁻¹, R² = {r2:.3f}')
ax.axhline(Css, color = 'grey', linestyle = '--', label = 'outdoor level (400 ppm, lower limit of fit)')
ax.set_xlabel('Minutes after the peak')
ax.set_ylabel('eCO₂ (ppm)')
ax.set_title('eCO₂ decay with the window shut')
ax.legend()
plt.tight_layout()
plt.savefig('graph_co2_decay_fit.png', dpi = 150)
plt.show()


#this is for window shut vs wondow open graph
shut = df[(df['time'] >= '2026-12-08 00:00') & (df['time'] < '2026-12-08 01:14')]
opened = df[(df['time'] >= '2026-12-08 02:00') & (df['time'] <= '2026-12-08 06:00')]

#a panal for each reading and the alert limit
panels = [('eCO2_ppm', 'eCO₂ (ppm)', 1000), ('temp_C', 'Temperature (°C)', 25), ('humidity_pct', 'Humidity (%)', 60)]

#a lovely bar chart comparing the averages
fig, axes = plt.subplots(1, 3, figsize = (12, 4.5))
for i in range(3):
    col, title, limit = panels[i]
    values = [shut[col].mean(), opened[col].mean()]
    print(title, '- shut:', round(values[0], 1), ' open:', round(values[1], 1))
    bars = axes[i].bar(['Window shut', 'Window open'], values, color = ['#D55E00', '#0072B2'])
    axes[i].bar_label(bars, fmt = '%.0f')
    axes[i].axhline(limit, color = 'black', linestyle = '--', linewidth = 1)
    axes[i].set_title(title)
    axes[i].set_ylim(0, max(values + [limit]) * 1.2)
fig.suptitle('Opening the window: better air, but a colder room')
plt.tight_layout()
plt.savefig('graph_window_tradeoff.png', dpi = 150)
#show me the graph >:-)
plt.show()