#imports for all of the modules used
import sqlite3
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import os 
import math
import numpy as np
from secrets_local import SCRIPT_ID, KEY

#changed the graphs so that they are readable on the poster
plt.rcParams.update({'font.size': 14})

#save the CSV's and the PNG's next to it
os.chdir(os.path.dirname(os.path.abspath(__file__)))

TEMP_OFFSET = 4.6 #subtraction from the temp values worked out using given thermometer
DOWNLOAD = False #if this is true then new data is pulled from the google sheets and if false then it just uses what is saved in data_raw.csv

if DOWNLOAD:
    #same web app as the arduino code but if download then the whole thing is pulled from sheets 
    url = f'https://script.google.com/macros/s/{SCRIPT_ID}/exec?key={KEY}&action=csv'
    raw = pd.read_csv(url) #pandas can read straight from the web link (very handy :) )
    raw.to_csv('data_raw.csv', index=False) #saves a copy and doesnt create a index since not needed
else:
    #if false then it just uses what was saved last time
    raw = pd.read_csv('data_raw.csv')
print('Loaded', len(raw), 'rows')

#create a new dataframe as copy so not editing the old one
df = raw[['time', 'device', 'temp_C', 'humidity_pct', 'eCO2_ppm', 'gas_accuracy']].copy()

#Turning the time into dates
df['time'] = pd.to_datetime(df['time'], dayfirst = True)
#remove duplicates
df = df.drop_duplicates().sort_values(['device', 'time'])

#turns columns to numbers and anything that isnt becomes a blank
for col in ['temp_C', 'humidity_pct', 'eCO2_ppm', 'gas_accuracy']:
    df[col] = pd.to_numeric(df[col], errors = 'coerce')

#removing bad readings and then showing the difference in df length
before = len(df)
df = df[(df['temp_C'] != 0) & (df['humidity_pct'] != 0)]
df = df[df['temp_C'].between(-10, 50) & df['humidity_pct'].between(0, 100)]
print('removed', before - len(df), 'bad rows')

#magnus fomrula to work out how much water the air can actually hold at the temp and corrects humidity
def sat_vp(T):
    return 6.112 * np.exp(17.62 * T / (243.12 + T))

#replacing raw temp values (wrong) with corrected temp values from temp calculation (correct :) )
df['temp_raw'] = df['temp_C']
df['temp_C'] = df['temp_raw'] - TEMP_OFFSET

#using the magnus formula with newly calculated temperature to correct humidity values (with clip to stop values over 100%)
df['humidity_pct'] = (df['humidity_pct'] * sat_vp(df['temp_raw']) / sat_vp(df['temp_C'])).clip(upper = 100)


#This marks the gaps in the data due to outages (shows minutes since the last reading)
#this was fixed later after adding self repair in the actual arduino code after finding and working out what caused crashes
df['gap_min'] = df.groupby('device')['time'].diff().dt.total_seconds() / 60
print('Gaps over 5 minutes:', (df['gap_min'] > 5).sum())

#print to get overview of data 
print(df.describe())

df.to_csv('data_clean.csv', index = False)
print('Saved data_clean.csv') #save the clean data

#which room to plot, and a colour for each eCO2 accuracy level (changed for colour blind accessability)
ROOM = 'roomA'
ACC_COLOURS = {0: '#D55E00', 1: '#E69F00', 2: '#56B4E9', 3: '#0072B2'}   # Okabe-Ito: colour-blind safe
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
    axes = axes.flatten() #turns the grid into a list of graphs
    
    #pair each small graph with a day
    for ax, day in zip(axes, days):
        d = smoother[smoother['date'] == day]

        if col == 'eCO2_ppm':
            #uses the dictionary of colours set up earlier to colour the dots based on the calibration
            for acc, colour in ACC_COLOURS.items():
                part = d[d['gas_accuracy'] == acc]
                ax.scatter(part['time'], part[col], s = 3, color = colour, label = f'accuracy {acc}')
        else:
            #temperature and humidity get normal lines
            ax.plot(d['time'], d[col], linewidth = 1, label = label)
        
        ax.axhline(limit, color = 'black', linestyle = '--', linewidth = 0.8, label = f'limit ({limit})')
        ax.set_title(day.strftime('%a %d %b'))
        ax.set_xlim(pd.Timestamp(day), pd.Timestamp(day) + pd.Timedelta(days = 1))
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour = [0, 6, 12, 18]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))

    #Tidy Up!!! 
    #hides empty spaces at the end of grid
    for ax in axes[len(days):]:
        ax.axis('off')

    #simplified to just have one shared key for whole figure in a dic instead of two lists
    key = {}
    for a in axes:
        handles, labels = a.get_legend_handles_labels()
        key.update(zip(labels, handles))
    fig.legend(key.values(), key.keys(), loc = 'lower center', ncol = 5, markerscale = 4)

    #final graph settings
    fig.supylabel(label)
    fig.suptitle(f'{ROOM}: {label} by day (5-minute averages)')
    plt.tight_layout(rect = [0, 0.05, 1, 1])
    plt.savefig(f'graph_{col}_by_day.png', dpi = 150)
    plt.show()


#time to create an SQL database >:-)
con = sqlite3.connect('room_monitor.db')

con.executescript('''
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
''')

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

#ask the database a question of daily summary based on below factors
summary = pd.read_sql('''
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
''', con)
print(summary.to_string(index = False))

#bar chart of the SQL summary with % of measured time over 1000 ppm each day
summary['day'] = pd.to_datetime(summary['day'])
summary = summary[summary['day'] != '2026-12-03']   #leave out the frozen-sensor day (sensor froze so got wrong values all day :( )

#days with under 6 hours of trustworthy data get a lighter bar
full_blue = '#0072B2'      #dark blue (colour-blind safe) then lighter blue so clear to see difference
lighter_blue = '#9ECAE1'     

colours = []
#picks dark or light colours for each day
for minutes in summary['minutes_logged']:
    if minutes >= 360:
        colours.append(full_blue)
    else:
        colours.append(lighter_blue)

#create a nice bar chart for % of time over 1000ppm each day
fig,ax = plt.subplots(figsize = (12,5))
bars = ax.bar(summary['day'].dt.strftime('%a %d %b'), summary['pct_over_1000ppm'], color = colours)
ax.bar_label(bars, fmt = '%.0f%%', fontsize = 11)

ax.set_ylabel(f'% of measured time over 1000 ppm')
ax.set_title('How often was the room too stuffy? (from the SQL database)')
ax.set_ylim(0, 100)
plt.xticks(rotation = 45, ha = 'right') #tilts so they dont overlap

#key explaining the two colours
from matplotlib.patches import Patch
ax.legend(handles = [Patch(color = full_blue, label = '6+ hours of data'),
                     Patch(color = lighter_blue, label = 'under 6 hours of data')])

plt.tight_layout()
plt.savefig('graph_sql_daily_summary.png', dpi = 150)
plt.show()

con.close() # closes the database :(