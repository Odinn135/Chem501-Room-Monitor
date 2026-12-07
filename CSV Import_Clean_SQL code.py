import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import os 
import math
import numpy as np
from secrets_local import SCRIPT_ID, KEY

os.chdir(os.path.dirname(os.path.abspath(__file__)))

TEMP_OFFSET = 4.6
DOWNLOAD = False

if DOWNLOAD:    
    url = f"https://script.google.com/macros/s/{SCRIPT_ID}/exec?key={KEY}&action=csv"
    raw = pd.read_csv(url)
    raw.to_csv("data_raw.csv", index=False)
else:
    raw = pd.read_csv('data_raw.csv')
print('Loaded', len(raw), 'rows')

df = raw[['time', 'device', 'temp_C', 'humidity_pct', 'eCO2_ppm', 'gas_accuracy']].copy()

#Turning the time into dates
df['time'] = pd.to_datetime(df['time'], dayfirst = True)
df = df.drop_duplicates().sort_values(['device', 'time'])

#Just ignoring the errors that it doesnt like
for col in ["temp_C", "humidity_pct", "eCO2_ppm", "gas_accuracy"]:
    df[col] = pd.to_numeric(df[col], errors = "coerce")

#removing bad readings and then showing the difference in df length
before = len(df)
df = df[(df["temp_C"] != 0) & (df["humidity_pct"] != 0)]
df = df[df["temp_C"].between(-10, 50) & df["humidity_pct"].between(0, 100)]
print("removed", before - len(df), "bad rows")

#the offset temperature calculation for when we work out how off the temp sensor is
def sat_vp(T):
    return 6.112 * np.exp(17.62 * T / (243.12 + T))

df["temp_raw"] = df["temp_C"]
df["temp_C"] = df["temp_raw"] - TEMP_OFFSET
df["humidity_pct"] = (df["humidity_pct"] * sat_vp(df["temp_raw"]) / sat_vp(df["temp_C"])).clip(upper = 100)

#This marks the gaps in the data currently due to outages (to be fixed)
df["gap_min"] = df.groupby("device")["time"].diff().dt.total_seconds() / 60
print("Gaps over 5 minutes:", (df["gap_min"] > 5).sum())

print(df.describe())
df.to_csv('data_clean.csv', index = False)
print('Saved data_clean.csv')

#making a copy for the plotting where gaps may break up the line
plot = df.copy()
plot.loc[plot['gap_min'] > 5, ['temp_C', 'humidity_pct', 'eCO2_ppm']] = None

#First Graph Creation
fig, ax = plt.subplots(figsize = (12, 4))

for device, d in plot.groupby('device'):
    ax.plot(d['time'], d['temp_C'], linewidth = 1, label = device)

#setting the axis for the graph up
ax.set_xlabel('time')
ax.set_ylabel('temperature (°C)')
ax.set_title('Room A Temperature')
ax.legend()
ax.xaxis.set_major_formatter(mdates.DateFormatter('%a %d %b'))
plt.tight_layout()
plt.savefig('graph_temperature.png', dpi = 150)
#plt.show()

#which room to plot, and a colour for each eCO2 accuracy level (red = least trustworthy, green = best)
ROOM = 'roomA'
ACC_COLOURS = {0: '#d62728', 1: '#ff7f0e', 2: '#bcbd22', 3: '#2ca02c'}
READINGS = [('temp_C', 'Temperature (°C)', 25),
            ('humidity_pct', 'Humidity (%)', 60),
            ('eCO2_ppm', 'eCO₂ (ppm)', 1000)]

#settings for the per-day graphs
ROOM = 'roomA'
ACC_COLOURS = {0: '#d62728', 1: '#ff7f0e', 2: '#bcbd22', 3: '#2ca02c'}
READINGS = [('temp_C', 'Temperature (°C)', 25),
            ('humidity_pct', 'Humidity (%)', 60),
            ('eCO2_ppm', 'eCO₂ (ppm)', 1000)]

#smooth jittery data into 5 minute intervals
smoother = (df[df['device'] == ROOM]
            .set_index('time')
            .resample('5min')
            .agg({'temp_C': 'mean', 'humidity_pct': 'mean', 'eCO2_ppm': 'mean', 'gas_accuracy': 'min'})
            .reset_index())
smoother['date'] = smoother['time'].dt.date

#working out which days are present and the grid size
days = sorted(smoother['date'].unique())
cols = 4
rows = math.ceil(len(days) / cols)

#one grid of daily graphs for each reading
for col, label, limit in READINGS:
    fig, axes = plt.subplots(rows, cols, figsize = (16, 3 * rows), sharey = True)
    axes = axes.flatten()

    for ax, day in zip(axes, days):
        d = smoother[smoother['date'] == day]

        if col == 'eCO2_ppm':
            for acc, colour in ACC_COLOURS.items():
                part = d[d['gas_accuracy'] == acc]
                ax.scatter(part['time'], part[col], s = 3, color = colour, label = f'accuracy {acc}')
        else:
            ax.plot(d['time'], d[col], linewidth = 1, label = label)

        ax.axhline(limit, color = 'black', linestyle = '--', linewidth = 0.8, label = f'limit ({limit})')
        ax.set_title(day.strftime('%a %d %b'))
        ax.set_xlim(pd.Timestamp(day), pd.Timestamp(day) + pd.Timedelta(days = 1))
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour = [0, 6, 12, 18]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))

    #Tidy Up!!!
    for ax in axes[len(days):]:
        ax.axis('off')

    #one shared key for the whole figure
    handles, labels = [], []
    for a in axes:
        for h, l in zip(*a.get_legend_handles_labels()):
            if l not in labels:
                handles.append(h)
                labels.append(l)
    fig.legend(handles, labels, loc = 'lower center', ncol = 5, markerscale = 4)

    fig.supylabel(label)
    fig.suptitle(f'{ROOM}: {label} by day (5-minute averages)')
    plt.tight_layout(rect = [0, 0.05, 1, 1])
    plt.savefig(f'graph_{col}_by_day.png', dpi = 150)
    plt.show()


#time to create an SQL database >:-)
con = sqlite3.connect('room_monitor.db')

con.executescript("""
DROP TABLE IF EXISTS readings;
DROP TABLE IF EXISTS devices;

CREATE TABLE devices (
    device_id  TEXT PRIMARY KEY,
    owner      TEXT,
    location   TEXT
);

CREATE TABLE readings (
    device_id     TEXT NOT NULL REFERENCES devices(device_id),
    time          TEXT NOT NULL,
    temp_C        REAL,
    humidity_pct  REAL,
    eCO2_ppm      REAL,
    gas_accuracy  INTEGER,
    gap_min       REAL,
    PRIMARY KEY (device_id, time)
);
""")

#fill the devices table
devices = pd.DataFrame({'device_id': df['device'].unique()})
devices.to_sql('devices', con, if_exists = 'append', index = False)

#fill the readings table
db = df.rename(columns = {'device': 'device_id'})
db = db[['device_id', 'time', 'temp_C', 'humidity_pct', 'eCO2_ppm', 'gas_accuracy', 'gap_min']]
db['time'] = db['time'].dt.strftime('%Y-%m-%d %H:%M:%S')
db = db.drop_duplicates(subset = ['device_id', 'time'])
db.to_sql('readings', con, if_exists = 'append', index = False)
con.commit()

#ask the database a question: daily summary
summary = pd.read_sql("""
    SELECT device_id,
           date(time)                     AS day,
           ROUND(AVG(temp_C), 1)          AS avg_temp,
           ROUND(MAX(temp_C), 1)          AS max_temp,
           ROUND(AVG(humidity_pct), 1)    AS avg_humidity,
           ROUND(AVG(eCO2_ppm))           AS avg_eCO2,
           SUM(eCO2_ppm > 1000) / 2       AS minutes_over_1000ppm,
           COUNT(*) / 2                   AS minutes_logged,
           ROUND(100.0 * SUM(eCO2_ppm > 1000) / COUNT(*), 1) AS pct_over_1000ppm
    FROM readings
    WHERE gas_accuracy >= 1
    GROUP BY device_id, day
    ORDER BY device_id, day
""", con)
print(summary.to_string(index = False))
con.close()