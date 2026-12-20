# Silver Palace Revelation simulator

- [Notebook](Silver%20Palace%20-%20Gacha%20Simulator.ipynb) — probability model, four-banner graphs and seeded Monte Carlo validation.
- [Interactive graphs](Silver%20Palace%20-%20Interactive%20Gacha%20Simulator.html) — download the HTML and open it in a browser. It runs offline. Start with **Next pull** and enter your counters or choose **8 straight 3★**.
- [Python CLI](../silver-palace-simulator.py) — standalone simulator alongside the other games' scripts.

```sh
python -m pip install numpy
python silver-palace-simulator.py limited-character --4plus-misses 8
python silver-palace-simulator.py limited-character --pulls 100 --count four --at-least 10 --samples 120000
```

The notebook also requires Matplotlib and a Python 3.10+ Jupyter kernel. The CLI covers limited and standard character and Motive banners. It can export both pull-by-pull and count probabilities as CSV.

Each pull yields exactly one rarity. The rolling model gives 4★ or higher by the tenth pull without a 4★ or 5★. That implies at least ten **4★-or-higher** results in 100 pulls. Any 5★ can satisfy the lower-rarity guarantee, so the count of exactly-4★ rewards can be smaller.

The two soft-pity fits interpolate published points. The rolling 4★ counter, off-banner 5★ assignment, and optional featured-4★ collision scenario are modeling assumptions. The notebook reports where model averages differ from the published overall rates. [Silver Studio’s December 19 rate clarification](https://silverpalace.elementagames.com/en-us/newsDetail?id=376) · [In-game rules and screenshots](https://allthings.how/silver-palace-how-to-pull-on-revelation-banners-and-check-your-pity/)
