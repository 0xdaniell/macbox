from math import cos, exp, pi, sin
from pathlib import Path
LOOP, FPS, START = 8.0, 60, 0.2
WORDS = {
    'Files': (213.4, 'M5.7 0V-72.8H55.6V-60H20.7V-41.6H53.1V-29.1H20.7V0ZM62.7 0V-52.2H77.1V0ZM69.8 -58.9Q66.3 -58.9 64 -61Q61.7 -63.2 61.7 -66.5Q61.7 -69.8 64 -71.9Q66.3 -74.1 69.8 -74.1Q73.3 -74.1 75.7 -71.9Q78 -69.8 78 -66.5Q78 -63.2 75.7 -61Q73.3 -58.9 69.8 -58.9ZM101.2 -72.8V0H86.8V-72.8ZM134.7 1.1Q126.8 1.1 120.9 -2.3Q115.1 -5.7 111.9 -11.9Q108.7 -18 108.7 -26Q108.7 -34 111.9 -40.2Q115.2 -46.3 120.9 -49.8Q126.7 -53.3 134.2 -53.3Q139.8 -53.3 144.5 -51.4Q149.1 -49.5 152.5 -46Q155.9 -42.4 157.8 -37.5Q159.6 -32.5 159.6 -26.4V-22.4H114V-31.6H152.6L146.1 -29.4Q146.1 -33.4 144.7 -36.3Q143.3 -39.2 140.7 -40.8Q138.1 -42.3 134.4 -42.3Q130.8 -42.3 128.2 -40.7Q125.6 -39.2 124.2 -36.3Q122.8 -33.4 122.8 -29.5V-23.2Q122.8 -19.1 124.3 -16Q125.7 -13 128.5 -11.3Q131.3 -9.7 135.1 -9.7Q137.9 -9.7 140 -10.5Q142.2 -11.3 143.7 -12.8Q145.2 -14.2 145.9 -16.2L159 -15.7Q158 -10.7 154.6 -6.9Q151.2 -3.1 146.1 -1Q141 1.1 134.7 1.1ZM188.3 1.2Q181.6 1.2 176.4 -0.8Q171.3 -2.8 168.1 -6.7Q164.9 -10.5 164.4 -15.9L178.4 -16.4Q179 -13 181.5 -11.1Q183.9 -9.2 188.2 -9.2Q192.3 -9.2 194.6 -10.7Q196.9 -12.3 196.9 -14.7Q196.9 -16.7 195.1 -18Q193.4 -19.3 190.1 -19.9L181 -21.7Q173.4 -23.2 169.5 -27Q165.6 -30.8 165.6 -36.8Q165.6 -41.8 168.3 -45.5Q171 -49.2 176 -51.2Q181 -53.2 187.7 -53.2Q194.3 -53.2 199.3 -51.2Q204.2 -49.1 207 -45.4Q209.9 -41.6 210.2 -36.4L197 -35.9Q196.7 -39 194.3 -40.9Q191.9 -42.9 188.1 -42.9Q184.4 -42.9 182.2 -41.4Q180 -39.8 180 -37.5Q180 -35.5 181.6 -34.2Q183.3 -32.8 186.4 -32.2L196.2 -30.3Q204.1 -28.7 207.8 -25.2Q211.5 -21.7 211.5 -16Q211.5 -10.8 208.6 -6.9Q205.6 -3.1 200.4 -0.9Q195.1 1.2 188.3 1.2Z'),
    'Photos': (324.2, 'M5.7 0V-72.8H34.3Q42.5 -72.8 48.5 -69.8Q54.4 -66.8 57.6 -61.4Q60.8 -56 60.8 -48.7Q60.8 -41.4 57.6 -36Q54.3 -30.7 48.3 -27.7Q42.3 -24.7 34.1 -24.7H14.3V-37.2H33Q37.1 -37.2 40 -38.6Q42.9 -40.1 44.4 -42.7Q45.9 -45.2 45.9 -48.7Q45.9 -52.3 44.4 -54.8Q42.9 -57.4 40 -58.8Q37.1 -60.2 33 -60.2H20.7V0ZM82.3 -29.3V0H67.9V-72.8H82.2V-38.8H79.9Q82.3 -45.6 86.8 -49.4Q91.3 -53.2 98.3 -53.2Q103.8 -53.2 107.9 -50.8Q112 -48.4 114.3 -43.9Q116.5 -39.3 116.5 -32.8V0H102.1V-30.2Q102.1 -35.4 99.6 -38.1Q97.1 -40.9 92.5 -40.9Q89.5 -40.9 87.2 -39.6Q84.9 -38.3 83.6 -35.8Q82.3 -33.2 82.3 -29.3ZM150.3 1.1Q142.4 1.1 136.5 -2.3Q130.5 -5.7 127.3 -11.8Q124 -17.9 124 -26Q124 -34.2 127.3 -40.3Q130.5 -46.5 136.5 -49.9Q142.4 -53.3 150.3 -53.3Q158.2 -53.3 164.1 -49.9Q170 -46.5 173.3 -40.3Q176.6 -34.2 176.6 -26Q176.6 -17.9 173.3 -11.8Q170 -5.7 164.1 -2.3Q158.2 1.1 150.3 1.1ZM150.3 -10.5Q153.9 -10.5 156.5 -12.4Q159.1 -14.3 160.6 -17.8Q162 -21.3 162 -26Q162 -30.9 160.6 -34.4Q159.1 -37.8 156.5 -39.7Q153.9 -41.6 150.3 -41.6Q146.7 -41.6 144.1 -39.8Q141.4 -37.9 140 -34.4Q138.6 -30.9 138.6 -26Q138.6 -21.3 140 -17.8Q141.4 -14.3 144.1 -12.4Q146.7 -10.5 150.3 -10.5ZM213.1 -52.2V-41H179.6V-52.2ZM188.2 -66.1H202.6V-15.9Q202.6 -13.3 203.7 -12.3Q204.8 -11.2 207.6 -11.2Q208.8 -11.2 210.4 -11.3Q212.1 -11.3 213 -11.3L213.4 -0.1Q211.9 0 209.5 0.1Q207.2 0.2 204.8 0.2Q196.3 0.2 192.3 -3.3Q188.2 -6.8 188.2 -13.9ZM243.9 1.1Q236 1.1 230.1 -2.3Q224.2 -5.7 220.9 -11.8Q217.6 -17.9 217.6 -26Q217.6 -34.2 220.9 -40.3Q224.2 -46.5 230.1 -49.9Q236 -53.3 243.9 -53.3Q251.8 -53.3 257.7 -49.9Q263.6 -46.5 266.9 -40.3Q270.2 -34.2 270.2 -26Q270.2 -17.9 266.9 -11.8Q263.6 -5.7 257.7 -2.3Q251.8 1.1 243.9 1.1ZM243.9 -10.5Q247.5 -10.5 250.1 -12.4Q252.7 -14.3 254.2 -17.8Q255.6 -21.3 255.6 -26Q255.6 -30.9 254.2 -34.4Q252.7 -37.8 250.1 -39.7Q247.5 -41.6 243.9 -41.6Q240.3 -41.6 237.7 -39.8Q235 -37.9 233.6 -34.4Q232.2 -30.9 232.2 -26Q232.2 -21.3 233.6 -17.8Q235 -14.3 237.7 -12.4Q240.3 -10.5 243.9 -10.5ZM299.1 1.2Q292.4 1.2 287.3 -0.8Q282.1 -2.8 278.9 -6.7Q275.8 -10.5 275.2 -15.9L289.3 -16.4Q289.8 -13 292.3 -11.1Q294.8 -9.2 299 -9.2Q303.1 -9.2 305.4 -10.7Q307.7 -12.3 307.7 -14.7Q307.7 -16.7 306 -18Q304.2 -19.3 300.9 -19.9L291.8 -21.7Q284.2 -23.2 280.3 -27Q276.4 -30.8 276.4 -36.8Q276.4 -41.8 279.1 -45.5Q281.8 -49.2 286.8 -51.2Q291.8 -53.2 298.5 -53.2Q305.2 -53.2 310.1 -51.2Q315 -49.1 317.9 -45.4Q320.7 -41.6 321 -36.4L307.8 -35.9Q307.6 -39 305.2 -40.9Q302.7 -42.9 298.9 -42.9Q295.2 -42.9 293 -41.4Q290.8 -39.8 290.8 -37.5Q290.8 -35.5 292.5 -34.2Q294.1 -32.8 297.3 -32.2L307 -30.3Q314.9 -28.7 318.6 -25.2Q322.3 -21.7 322.3 -16Q322.3 -10.8 319.4 -6.9Q316.4 -3.1 311.2 -0.9Q305.9 1.2 299.1 1.2Z'),
    'File': (156.0, 'M6.6 0V-72.8H54.4V-62.3H18.7V-41.2H51.6V-30.9H18.7V0ZM62.2 0V-52.2H73.8V0ZM68 -60.3Q65 -60.3 63 -62.3Q61 -64.3 61 -67.1Q61 -69.9 63 -71.9Q65 -73.8 68 -73.8Q71 -73.8 73 -71.9Q75.1 -69.9 75.1 -67.1Q75.1 -64.2 73 -62.3Q71 -60.3 68 -60.3ZM96.2 -72.8V0H84.6V-72.8ZM129.8 1.2Q122 1.2 116.3 -2.3Q110.7 -5.8 107.6 -11.9Q104.5 -18 104.5 -26Q104.5 -34 107.7 -40.1Q110.8 -46.3 116.3 -49.8Q121.9 -53.3 129.2 -53.3Q134.6 -53.3 139.1 -51.4Q143.5 -49.6 146.8 -46Q150.1 -42.5 151.9 -37.5Q153.7 -32.5 153.7 -26.3V-23H109.6V-31.2H147.8L142.6 -28.9Q142.6 -33.5 141 -36.8Q139.4 -40.2 136.4 -42.1Q133.5 -43.9 129.3 -43.9Q125.2 -43.9 122.2 -42.1Q119.2 -40.2 117.6 -36.9Q116 -33.5 116 -29.1V-23.9Q116 -19.1 117.6 -15.6Q119.3 -12 122.4 -10.1Q125.6 -8.2 130 -8.2Q133.1 -8.2 135.6 -9.1Q138 -10 139.7 -11.8Q141.3 -13.5 142.1 -15.8L153 -15.3Q151.9 -10.4 148.7 -6.7Q145.5 -3 140.6 -0.9Q135.7 1.2 129.8 1.2Z'),
    'Edit': (172.5, 'M6.6 0V-72.8H55.8V-62.3H18.7V-42.1H53V-31.8H18.7V-10.5H55.8V0ZM84.5 1Q77.9 1 72.8 -2.3Q67.7 -5.7 64.9 -11.8Q62.1 -17.9 62.1 -26.1Q62.1 -34.3 65 -40.4Q67.8 -46.5 72.8 -49.8Q77.9 -53.2 84.5 -53.2Q88.2 -53.2 91.2 -52.1Q94.1 -51 96.4 -49.1Q98.6 -47.1 100.1 -44.5H100.3V-72.8H111.9V0H100.5V-8H100.3Q98.8 -5.3 96.5 -3.2Q94.2 -1.2 91.2 -0.1Q88.2 1 84.5 1ZM87.2 -8.7Q91.4 -8.7 94.5 -10.9Q97.5 -13.1 99.2 -17Q100.9 -20.9 100.9 -26.1Q100.9 -31.4 99.2 -35.3Q97.6 -39.2 94.5 -41.3Q91.4 -43.5 87.2 -43.5Q83.1 -43.5 80.2 -41.4Q77.2 -39.3 75.5 -35.5Q73.9 -31.6 73.9 -26.1Q73.9 -20.7 75.5 -16.8Q77.2 -12.9 80.2 -10.8Q83.2 -8.7 87.2 -8.7ZM122.7 0V-52.2H134.3V0ZM128.5 -60.3Q125.5 -60.3 123.5 -62.3Q121.4 -64.3 121.4 -67.1Q121.4 -69.9 123.5 -71.9Q125.5 -73.8 128.5 -73.8Q131.5 -73.8 133.5 -71.9Q135.5 -69.9 135.5 -67.1Q135.5 -64.2 133.5 -62.3Q131.5 -60.3 128.5 -60.3ZM171 -52.2V-42.9H140V-52.2ZM148.8 -66.1H160.4V-14.5Q160.4 -11.7 161.6 -10.5Q162.8 -9.3 165.8 -9.3Q166.9 -9.3 168.4 -9.3Q169.9 -9.4 170.9 -9.4L171.3 -0.1Q169.9 0 167.9 0.1Q165.9 0.2 164 0.2Q156.4 0.2 152.6 -3.1Q148.8 -6.4 148.8 -13Z'),
    'View': (224.0, 'M27.2 0 1.1 -72.8H14.2L27.8 -33.5Q29.5 -28.3 31.6 -21.3Q33.7 -14.4 36.5 -5.2H33.2Q35.9 -14.4 38 -21.4Q40.1 -28.3 41.7 -33.5L54.9 -72.8H67.9L42.2 0ZM73.9 0V-52.2H85.5V0ZM79.7 -60.3Q76.7 -60.3 74.7 -62.3Q72.6 -64.3 72.6 -67.1Q72.6 -69.9 74.7 -71.9Q76.7 -73.8 79.7 -73.8Q82.7 -73.8 84.7 -71.9Q86.7 -69.9 86.7 -67.1Q86.7 -64.2 84.7 -62.3Q82.7 -60.3 79.7 -60.3ZM119.1 1.2Q111.3 1.2 105.6 -2.3Q99.9 -5.8 96.9 -11.9Q93.8 -18 93.8 -26Q93.8 -34 97 -40.1Q100.1 -46.3 105.6 -49.8Q111.2 -53.3 118.5 -53.3Q123.9 -53.3 128.3 -51.4Q132.8 -49.6 136.1 -46Q139.4 -42.5 141.2 -37.5Q143 -32.5 143 -26.3V-23H98.9V-31.2H137.1L131.9 -28.9Q131.9 -33.5 130.3 -36.8Q128.7 -40.2 125.7 -42.1Q122.7 -43.9 118.6 -43.9Q114.5 -43.9 111.5 -42.1Q108.5 -40.2 106.9 -36.9Q105.3 -33.5 105.3 -29.1V-23.9Q105.3 -19.1 106.9 -15.6Q108.6 -12 111.7 -10.1Q114.9 -8.2 119.3 -8.2Q122.4 -8.2 124.8 -9.1Q127.3 -10 128.9 -11.8Q130.6 -13.5 131.3 -15.8L142.3 -15.3Q141.2 -10.4 138 -6.7Q134.8 -3 129.9 -0.9Q125 1.2 119.1 1.2ZM162.6 0 146.5 -52.2H158.7L164.3 -31.7Q165.7 -26.3 167.1 -20.5Q168.5 -14.7 169.8 -8.6H168.2Q169.7 -14.6 171.1 -20.4Q172.5 -26.3 174 -31.7L179.7 -52.2H190.6L196.2 -31.7Q197.7 -26.3 199.1 -20.5Q200.5 -14.6 201.9 -8.6H200.3Q201.7 -14.6 203.1 -20.4Q204.4 -26.3 205.8 -31.7L211.4 -52.2H223.7L207.7 0H195.7L189.3 -22.1Q188.4 -25.4 187.5 -28.8Q186.6 -32.3 185.7 -35.8Q184.9 -39.4 183.9 -42.8H186.4Q185.5 -39.4 184.6 -35.8Q183.7 -32.3 182.8 -28.8Q181.9 -25.3 180.9 -22.1L174.5 0Z'),
    '9:41': (185.0, 'M28.8 1.1Q22 1.1 16.8 -1.5Q11.6 -4.1 8.4 -8.6Q5.2 -13.2 4.5 -19.1H16.1Q17.1 -14.5 20.3 -11.7Q23.6 -8.9 28.6 -8.9Q34.2 -8.9 37.9 -12.1Q41.6 -15.2 43.5 -20.9Q45.4 -26.6 45.4 -34.1H45.2Q43.4 -31.3 40.7 -29.3Q38.1 -27.3 34.7 -26.2Q31.3 -25.2 27.5 -25.2Q20.8 -25.2 15.4 -28.3Q10.1 -31.4 7.1 -36.9Q4 -42.3 4 -49.2Q4 -56.5 7.3 -62.1Q10.6 -67.6 16.4 -70.8Q22.2 -73.9 29.8 -73.9Q35.9 -73.9 40.9 -71.7Q45.9 -69.4 49.5 -65.1Q53 -60.7 55 -54.1Q56.9 -47.5 56.9 -38.8Q56.9 -29.6 55.1 -22.3Q53.3 -14.9 49.7 -9.7Q46.2 -4.4 40.9 -1.6Q35.7 1.1 28.8 1.1ZM29.6 -34.9Q32.6 -34.9 35.2 -36Q37.8 -37.1 39.7 -39.1Q41.7 -41.1 42.8 -43.7Q43.9 -46.3 43.9 -49.4Q43.9 -53.4 42 -56.7Q40.1 -60 37 -62Q33.8 -63.9 29.8 -63.9Q25.9 -63.9 22.6 -62Q19.4 -60 17.6 -56.7Q15.7 -53.4 15.7 -49.3Q15.7 -45.2 17.5 -41.9Q19.3 -38.7 22.5 -36.8Q25.7 -34.9 29.6 -34.9ZM72.5 0.8Q69.4 0.8 67.3 -1.3Q65.1 -3.4 65.1 -6.5Q65.1 -9.6 67.3 -11.7Q69.4 -13.8 72.5 -13.8Q75.6 -13.8 77.7 -11.7Q79.8 -9.6 79.8 -6.5Q79.8 -3.4 77.7 -1.3Q75.6 0.8 72.5 0.8ZM72.5 -35.6Q69.4 -35.6 67.3 -37.7Q65.1 -39.9 65.1 -42.9Q65.1 -46 67.3 -48.1Q69.4 -50.3 72.5 -50.3Q75.6 -50.3 77.7 -48.1Q79.8 -46 79.8 -42.9Q79.8 -39.9 77.7 -37.7Q75.6 -35.6 72.5 -35.6ZM87.3 -16V-25.6L120.1 -72.8H127.7V-60.1H123.3L99.7 -26.1V-25.9H145.1V-16ZM123.5 0V-18.8L123.5 -23.2V-72.8H135V0ZM179.5 -72.8V0H167.7V-61.3H167.5L150.1 -49.7V-61.1L167.7 -72.8Z'),
    '30': (119.8, 'M31 1.2Q22.2 1.2 16.1 -2.2Q10.1 -5.5 6.9 -11.2Q3.7 -16.8 3.7 -23.8H17Q17 -19.4 18.6 -16.2Q20.3 -13.1 23.4 -11.4Q26.5 -9.7 30.8 -9.7Q34.9 -9.7 38 -11.2Q41.2 -12.6 42.9 -15.2Q44.6 -17.7 44.6 -21.2Q44.6 -24.4 42.8 -26.9Q40.9 -29.3 37.5 -30.6Q34.2 -32 29.6 -32H23.3V-42.3H29.6Q33.7 -42.3 36.7 -43.5Q39.7 -44.8 41.4 -47Q43 -49.2 43 -52.3Q43 -55.6 41.5 -58.1Q39.9 -60.5 37.2 -61.9Q34.4 -63.2 30.7 -63.2Q26.9 -63.2 24.1 -61.7Q21.3 -60.2 19.8 -57.5Q18.2 -54.8 18.2 -51.1H5.2Q5.2 -57.7 8.4 -62.9Q11.5 -68 17.3 -71Q23 -73.9 30.8 -73.9Q38.1 -73.9 43.8 -71.3Q49.5 -68.7 52.7 -64.1Q56 -59.6 56 -53.6Q56 -47.6 52.2 -43.4Q48.4 -39.2 42.2 -37.9V-37.7Q47.2 -37 50.8 -34.6Q54.4 -32.1 56.3 -28.5Q58.2 -24.8 58.2 -20.5Q58.2 -14.2 54.7 -9.3Q51.2 -4.4 45.1 -1.6Q39 1.2 31 1.2ZM90.7 1.2Q81.8 1.2 75.3 -3.4Q68.9 -8 65.4 -16.4Q61.9 -24.8 61.9 -36.3Q61.9 -47.9 65.4 -56.3Q68.9 -64.8 75.3 -69.3Q81.8 -73.9 90.7 -73.9Q99.7 -73.9 106.1 -69.3Q112.6 -64.8 116 -56.3Q119.5 -47.9 119.5 -36.3Q119.5 -24.8 116 -16.4Q112.6 -8 106.1 -3.4Q99.7 1.2 90.7 1.2ZM90.7 -10Q95.6 -10 99.2 -13.2Q102.7 -16.4 104.6 -22.3Q106.5 -28.2 106.5 -36.3Q106.5 -44.6 104.6 -50.5Q102.7 -56.4 99.2 -59.6Q95.6 -62.7 90.7 -62.7Q85.8 -62.7 82.3 -59.6Q78.7 -56.4 76.8 -50.5Q74.9 -44.6 74.9 -36.3Q74.9 -28.2 76.8 -22.3Q78.7 -16.4 82.3 -13.2Q85.8 -10 90.7 -10Z'),
}

defs = []


def number(value, digits=1):
    text = f"{value:.{digits}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("", "-0") else text


def clamp(p):
    return min(1, max(0, p))


def smooth(p):
    p = clamp(p)
    return p * p * (3 - 2 * p)


def spring(x, speed, damping):
    return 0 if x <= 0 else 1 - exp(-damping * x) * (cos(speed * x) + damping / speed * sin(speed * x))


def between(a, b, p):
    return a + (b - a) * p


def simplify(times, values, tolerance):
    keep, stack = {0, len(times) - 1}, [(0, len(times) - 1)]
    while stack:
        a, b = stack.pop()
        worst, at = 1, None
        for i in range(a + 1, b):
            u = (times[i] - times[a]) / (times[b] - times[a])
            miss = max(abs(p + (q - p) * u - v) for p, q, v in zip(values[a], values[b], values[i])) / tolerance
            if miss > worst:
                worst, at = miss, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return sorted(keep)


def sampled(value):
    count = round(LOOP * FPS)
    values = [value((START + i / FPS) % LOOP) for i in range(count)]
    return [i / count for i in range(count + 1)], values + values[:1]


def track(value, tolerance, write):
    times, values = sampled(value)
    keep = simplify(times, values, tolerance)
    return (f'dur="{number(LOOP)}s" repeatCount="indefinite" values="{";".join(write(values[i]) for i in keep)}" '
            f'keyTimes="{";".join(number(times[i], 4) for i in keep)}"/>')


def animate(name, value, digits=1, tolerance=0.08):
    return f'<animate attributeName="{name}" ' + track(lambda t: (value(t),), tolerance, lambda v: number(v[0], digits))


def move(kind, value, digits=2, tolerance=0.05):
    return f'<animateTransform attributeName="transform" type="{kind}" ' + track(value, tolerance, lambda v: " ".join(number(x, digits) for x in v))


def switch(name, value):
    times, values = sampled(value)
    keep = [i for i in range(len(times) - 1) if i == 0 or values[i] != values[i - 1]]
    return (f'<animate attributeName="{name}" calcMode="discrete" dur="{number(LOOP)}s" repeatCount="indefinite" '
            f'values="{";".join(values[i] for i in keep)}" keyTimes="{";".join(number(times[i], 4) for i in keep)}"/>')


def fade(value, content):
    return f'<g opacity="{number(value(START), 2)}">{animate("opacity", value, 3, .008)}{content}</g>'


def rect(x, y, w, h, fill, r=0, more="", inside=""):
    tail = f">{inside}</rect>" if inside else "/>"
    return f'<rect x="{number(x)}" y="{number(y)}" width="{number(w)}" height="{number(h)}"' + (f' rx="{number(r)}"' if r else "") + f' fill="{fill}"{more}{tail}'


def path(d, fill, more="", inside=""):
    tail = f">{inside}</path>" if inside else "/>"
    return f'<path d="{d}" fill="{fill}"{more}{tail}'


def line(points):
    return "M" + "L".join(f"{number(x, 2)} {number(y, 2)}" for x, y in points) + "Z"


def word(text, x, y, size, fill, end=False, more=""):
    wide, d = WORDS[text]
    k = size / 100
    return f'<path transform="translate({number(x - wide * k if end else x, 2)} {number(y, 2)}) scale({number(k, 3)})" d="{d}" fill="{fill}"{more}/>'


def gradient(name, stops, more='x2="0" y2="1"', kind="linear"):
    defs.append(f'<{kind}Gradient id="{name}" {more}>' + "".join(
        f'<stop offset="{s[0]}" stop-color="{s[1]}"' + (f' stop-opacity="{s[2]}"' if len(s) > 2 else "") + "/>" for s in stops) + f"</{kind}Gradient>")
    return f"url(#{name})"

CX=36
SX,SY,SW,SH=CX-330,-212,660,424
ICON,GAP,BASE,N=60,9,196,6
FILES,PHOTOS=0,3
ease=lambda t,a,b: smooth((t-a)/(b-a))
def halo(x,y,w,h,r,n=12,step=4,a=.03,dy=10):
    return "".join(rect(x-s,y-s+dy,w+2*s,h+2*s,"#02040c",r+s,f' opacity="{a}"') for s in range(0,n*step,step))
WIN={FILES:(CX-205,-150,410,262),PHOTOS:(CX-190,-156,400,268)}
button=lambda k:(WIN[k][0]+54,WIN[k][1]+28)
REST=(CX+128,34)
def layout(px,near):
    base=[CX+(i-(N-1)/2)*(ICON+GAP) for i in range(N)]
    s=[1+.42*near*exp(-((b-px)/78)**2) for b in base]
    total=sum(ICON*v for v in s)+GAP*(N-1)
    x=CX-total/2; out=[]
    for v in s:
        out.append((x+ICON*v/2,v)); x+=ICON*v+GAP
    return out,total
def seat(i):
    x=CX+(i-(N-1)/2)*(ICON+GAP)
    return layout(x,1)[0][i][0]
MOVES=[(.55,1.1,1.1,button(FILES)),(1.5,2.4,1.95,(seat(PHOTOS)+2,152)),(3.0,3.65,3.65,REST),(4.55,5.1,5.1,button(PHOTOS)),(5.5,6.4,5.95,(seat(FILES)+2,152)),(6.95,7.6,7.6,REST)]
CLICKS=(1.24,2.52,5.24,6.52)
def cursor(t):
    x,y=REST
    for a,bx,by,(nx,ny) in MOVES:
        x=between(x,nx,ease(t,a,bx)); y=between(y,ny,ease(t,a,by))
    return x,y
near=lambda t: smooth((cursor(t)[1]-88)/60)
dock=lambda t: layout(cursor(t)[0],near(t))
def hop(t,at):
    u=t-at
    return -34*sin(pi*u/.36) if 0<u<.36 else -12*sin(pi*(u-.36)/.24) if .36<=u<.6 else 0
def shown(k):
    if k==PHOTOS: return lambda t: spring(t-2.66,9,9.5) if t<5.28 else 1-smooth((t-5.28)/.36)
    return lambda t: 1-smooth((t-1.28)/.36) if t<4 else spring(t-6.66,9,9.5)
gradient("rim",((0,"#f4f6fb"),(.35,"#a9b0c1"),(.7,"#dfe3ec"),(1,"#7d8597")),'x2="1" y2="1"')
gradient("sea",((0,"#0b2a7a"),(.5,"#1f6fe5"),(1,"#7fd0ff")),'x2=".5" y2="1"')
gradient("w1",((0,"#2f8bff"),(1,"#0c3fae")),'x2="1" y2="1"')
gradient("w2",((0,"#8fe0ff"),(1,"#2a7bf0")),'x2="1" y2="1"')
gradient("w3",((0,"#e9fbff"),(1,"#63bdf8")),'x2="1" y2="1"')
gradient("w4",((0,"#123a9c"),(1,"#0a1f5e")),'x2="1" y2="1"')
defs.append(f'<clipPath id="s">{rect(SX,SY,SW,SH,"#000",24)}</clipPath>')
wall=rect(SX,SY,SW,SH,"url(#sea)")
wall+=path(f"M{SX} -40C{SX+150} -190 {SX+300} 20 {SX+430} -70S{SX+610} -230 {SX+SW} -170V{SY+SH}H{SX}Z","url(#w1)")
wall+=path(f"M{SX} 70C{SX+140} -70 {SX+280} 110 {SX+420} 10S{SX+600} -90 {SX+SW} -60V{SY+SH}H{SX}Z","url(#w2)")
wall+=path(f"M{SX} 150C{SX+170} 30 {SX+270} 180 {SX+430} 90S{SX+600} 10 {SX+SW} 40V{SY+SH}H{SX}Z","url(#w3)")
wall+=path(f"M{SX} 210C{SX+170} 110 {SX+290} 230 {SX+450} 160S{SX+610} 110 {SX+SW} 130V{SY+SH}H{SX}Z","url(#w1)")
front=lambda t: "visible" if 1.5<=t<5.5 else "hidden"
back=lambda t: "hidden" if front(t)=="visible" else "visible"
def label(text,when):
    out=word(text,SX+24,SY+27,23,"#fff"); x=SX+24+WORDS[text][0]*.23+20
    for m in ("File","Edit","View"):
        out+=word(m,x,SY+27,22,"#fff"); x+=WORDS[m][0]*.22+18
    return f'<g visibility="{when(START)}">{switch("visibility",when)}{out}</g>'
bar=rect(SX,SY,SW,38,"#061a4d",0,' opacity=".28"')+label("Files",back)+label("Photos",front)
bar+=word("9:41",SX+SW-22,SY+27,22,"#fff",True)
bx=SX+SW-128
bar+=f'<rect x="{bx}" y="{SY+12}" width="32" height="16" rx="5" fill="none" stroke="#fff" stroke-width="2.500"/>'+rect(bx+4,SY+16,20,8,"#fff",2)+rect(bx+34,SY+17,3,6,"#fff",1.5)
wx=bx-26
bar+=path(f"M{wx-14} {SY+17}A20 20 0 0 1 {wx+14} {SY+17}M{wx-7.5} {SY+23}A11 11 0 0 1 {wx+7.5} {SY+23}","none",' stroke="#fff" stroke-width="3.500" stroke-linecap="round"')+f'<circle cx="{wx}" cy="{SY+28}" r="2.800" fill="#fff"/>'
def lights(x,y):
    return "".join(f'<circle cx="{x+28+i*26}" cy="{y+28}" r="9" fill="{c}"/>' for i,c in enumerate(("#ff5f57","#febc2e","#28c840")))
def folder(x,y,k=1):
    return f'<g transform="translate({x} {y}) scale({k})"><path d="M-36 -20A8 8 0 0 1 -28 -28H-10L-2 -19H28A8 8 0 0 1 36 -11V20A8 8 0 0 1 28 28H-28A8 8 0 0 1 -36 20Z" fill="#2f9bf0"/><path d="M-36 -8A8 8 0 0 1 -28 -16H28A8 8 0 0 1 36 -8V20A8 8 0 0 1 28 28H-28A8 8 0 0 1 -36 20Z" fill="url(#fold)"/></g>'
gradient("fold",((0,"#8fd6ff"),(1,"#4bb0f8")))
def landscape(x,y,w,h):
    gradient("dusk",((0,"#2b2a72"),(.4,"#b4508c"),(.68,"#ff9a6b"),(1,"#ffd9a0")))
    X=lambda p:number(x+w*p); Y=lambda p:number(y+h*p)
    return (rect(x,y,w,h,"url(#dusk)")+f'<circle cx="{X(.66)}" cy="{Y(.42)}" r="34" fill="#fff0c9"/>'
      +path(f"M{X(0)} {Y(.66)}L{X(.2)} {Y(.36)}L{X(.33)} {Y(.56)}L{X(.47)} {Y(.28)}L{X(.72)} {Y(.66)}L{X(.86)} {Y(.5)}L{X(1)} {Y(.66)}V{Y(1)}H{X(0)}Z","#7b3a78")
      +path(f"M{X(0)} {Y(.78)}C{X(.25)} {Y(.56)} {X(.45)} {Y(.86)} {X(.7)} {Y(.7)}S{X(.95)} {Y(.62)} {X(1)} {Y(.66)}V{Y(1)}H{X(0)}Z","#43205c")
      +path(f"M{X(0)} {Y(.94)}C{X(.3)} {Y(.74)} {X(.5)} {Y(1)} {X(1)} {Y(.82)}V{Y(1)}H{X(0)}Z","#1f1038"))
def window(k):
    x,y,w,h=WIN[k]
    defs.append(f'<clipPath id="c{k}">{rect(x,y,w,h,"#000",22)}</clipPath>')
    if k==FILES:
        inside=rect(x,y,w,h,"#fff")+rect(x,y,112,h,"#e8eef7")
        for i,c in enumerate(("#0a84ff","#8a93a6","#8a93a6")):
            if i==0: inside+=rect(x+14,y+66,84,38,"#0a84ff",11)
        inside+=folder(x+56,y+85,.42).replace("#2f9bf0","#fff").replace("url(#fold)","#fff")
        inside+=path(f"M{x+42} {y+140}L{x+56} {y+127}L{x+70} {y+140}V{y+153}H{x+42}Z","#7d879b",' stroke="#7d879b" stroke-width="3" stroke-linejoin="round"')
        inside+=path(f"M{x+56} {y+176}V{y+198}M{x+46} {y+189}L{x+56} {y+199}L{x+66} {y+189}M{x+42} {y+207}H{x+70}","none",' stroke="#7d879b" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"')
        for r in range(2):
            for c in range(3): inside+=folder(x+166+c*91,y+84+r*96,1)
    else: inside=landscape(x,y,w,h)
    art=halo(x,y,w,h,22,14,2,.018,9)+f'<g clip-path="url(#c{k})">{inside}</g>'+lights(x,y)
    p=shown(k); tx,ty=seat(k),150; cx,cy=x+w/2,y+h/2
    pos=lambda t:(between(tx,cx,p(t)),between(ty,cy,p(t)))
    size=lambda t:(max(.02,between(.1,1,p(t))),)
    seen=lambda t:clamp(p(t)*5)
    return f'<g opacity="{number(seen(START),2)}">{animate("opacity",seen,3,.008)}<g>{move("translate",pos,2,.05)}<g>{move("scale",size,4,.0006)}<g transform="translate({number(-cx)} {number(-cy)})">{art}</g></g></g></g>'
def tile(fill,art): return rect(-30,-60,60,60,fill,15)+f'<g transform="translate(0 -30)">{art}</g>'
needle='<g transform="rotate(42)"><path d="M0 -19L6 0H-6Z" fill="#ff453a"/><path d="M0 19L6 0H-6Z" fill="#fff"/></g>'
petals="".join(f'<rect x="-6.500" y="-22" width="13" height="21" rx="6.500" fill="{c}" fill-opacity=".9" transform="rotate({i*45})"/>' for i,c in enumerate(("#ff9f0a","#ffd60a","#a4d65e","#30c06a","#32ade6","#5e5ce6","#bf5af2","#ff375f")))
icons=[
 tile(gradient("i0",((0,"#3aa0ff"),(1,"#0a5be0"))),folder(0,1,.6).replace("#2f9bf0","#bfe3ff").replace("url(#fold)","#fff")),
 tile("#fff",f'<circle r="24" fill="{gradient("i1",((0,"#35b6ff"),(1,"#0a62e8")))}"/>'+needle),
 tile(gradient("i2",((0,"#4fc3ff"),(1,"#0a6cf5"))),'<rect x="-20" y="-14" width="40" height="28" rx="5" fill="#fff"/><path d="M-18 -11L0 4L18 -11" fill="none" stroke="#1b7df0" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'),
 tile("#fff",petals),
 tile(gradient("i4",((0,"#ff6b81"),(1,"#f5234d"))),'<path d="M-7 13V-12L14 -17V8" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/><ellipse cx="-12" cy="14" rx="7.500" ry="6" fill="#fff"/><ellipse cx="9" cy="9" rx="7.500" ry="6" fill="#fff"/>'),
 rect(-30,-60,60,60,"#fff",15)+path("M-30 -42V-45A15 15 0 0 1 -15 -60H15A15 15 0 0 1 30 -45V-42Z","#ff3b30")+word("30",-WORDS["30"][0]*.17,-10,34,"#1c1e26")]
panel=f'<rect y="{BASE-72}" height="84" rx="25" fill="#eaf4ff" fill-opacity=".42" stroke="#fff" stroke-opacity=".55" stroke-width="2" x="{number(CX-dock(START)[1]/2-14)}" width="{number(dock(START)[1]+28)}">{animate("x",lambda t:CX-dock(t)[1]/2-14,1,.08)}{animate("width",lambda t:dock(t)[1]+28,1,.12)}</rect>'
def docked(i):
    at={PHOTOS:2.54,FILES:6.54}.get(i,99)
    return f'<g>{move("translate",lambda t:(dock(t)[0][i][0],BASE+hop(t,at)),2,.06)}<g>{move("scale",lambda t:(dock(t)[0][i][1],),4,.0012)}{icons[i]}</g></g>'
arrow='<path d="M0 0V43L10.500 33.500L17.500 49.500L26 45.800L19 30.200H32.500Z" fill="#0c0d12" stroke="#fff" stroke-width="4.500" stroke-linejoin="round"/>'
press=lambda t:(1.08-.2*max((ease(t,c-.1,c)*(1-ease(t,c+.02,c+.16)) for c in CLICKS)),)
pointer=f'<g>{move("translate",cursor,2,.06)}<g>{move("scale",press,4,.002)}{arrow}</g></g>'
frame=halo(SX-9,SY-9,SW+18,SH+18,33,14,2,.014,9)+rect(SX-11,SY-11,SW+22,SH+22,"url(#rim)",35)+rect(SX-8,SY-8,SW+16,SH+16,"#07080c",32)
gradient("ice",((0,"#ffe48f"),(1,"#ffb21f")),'x2="1" y2="1"')
gradient("coat",((0,"#2b2e3a"),(1,"#0c0d12")))
gradient("belly",((0,"#fff"),(1,"#dfe5ef")))
tux=(rect(-92,-92,184,184,"url(#ice)",46)+rect(-90.5,-90.5,181,181,"none",44.5,' stroke="#fff" stroke-opacity=".55" stroke-width="3"')
 +'<g transform="translate(0 3) scale(.93)"><path d="M-46 66C-60 60 -58 78 -34 80C-14 82 -6 74 -12 64ZM46 66C60 60 58 78 34 80C14 82 6 74 12 64Z" fill="#ff8a1f"/>'
 +'<path d="M-40 -4C-62 14 -70 40 -60 50C-52 54 -44 40 -38 26ZM40 -4C62 14 70 40 60 50C52 54 44 40 38 26Z" fill="#0c0d12"/>'
 +'<path d="M0 -80C30 -80 40 -58 40 -34C40 -8 54 8 52 38C50 64 28 74 0 74S-50 64 -52 38C-54 8 -40 -8 -40 -34C-40 -58 -30 -80 0 -80Z" fill="url(#coat)"/>'
 +'<path d="M0 -58C10 -66 30 -58 28 -36C27 -22 22 -14 26 -2C34 14 38 24 37 38C35 58 18 66 0 66S-35 58 -37 38C-38 24 -34 14 -26 -2C-22 -14 -27 -22 -28 -36C-30 -58 -10 -66 0 -58Z" fill="url(#belly)"/>'
 +'<circle cx="-13" cy="-40" r="6.500" fill="#0c0d12"/><circle cx="13" cy="-40" r="6.500" fill="#0c0d12"/><path d="M-15 -23Q0 -36 15 -23Q0 -6 -15 -23Z" fill="#ff8a1f"/></g>')
def float_(x,y,r,art):
    return f'<g>{move("translate",lambda t:(x+3*sin(2*pi*t/LOOP),y+8*cos(2*pi*t/LOOP)),2,.08)}<g>{move("rotate",lambda t:(r+2*sin(2*pi*t/LOOP+.8),),2,.03)}{halo(-92,-92,184,184,46,14,2,.017,8)}{art}</g></g>'
screen=f'<g clip-path="url(#s)">{wall}{bar}{panel}{"".join(docked(i) for i in range(N))}{window(FILES)}{window(PHOTOS)}{pointer}</g>'
body=frame+screen+float_(-318,152,-8,tux)
box="-440 -252 850 546"
Path(__file__).with_name("hero.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" width="1700" height="1092"><defs>{"".join(defs)}</defs>{body}</svg>')
