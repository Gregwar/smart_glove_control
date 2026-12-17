# Smart glove control

Lire le gant intelligent depuis Python : quatre capteurs de flexion (index, majeur, annulaire, auriculaire) et une
centrale inertielle (accéléromètre et gyroscope) sur le dos de la main, lus par un Arduino Uno branché en USB.

| Dossier / fichier | Contenu |
|---|---|
| `stl/` | pièces à imprimer en TPU 95A, sans supports : `board_mount.stl` et `finger_unit_<doigt>.stl` (4 doigts) |
| `firmware/smart_glove/` | firmware de l'Arduino Uno |
| `smart_glove/` | paquet Python (moniteur, client, visualiseur de rejeu) |
| `monitor.py` | lit le gant, l'affiche en 3D et publie ses données |
| `replay_viewer.py` | affiche un enregistrement en 3D |
| `example_read.py`, `example_record.py`, `example_replay.py` | exemples |

## 1. Installation

Téléversez le firmware sur l'Arduino Uno avec l'IDE Arduino : ouvrez `firmware/smart_glove/smart_glove.ino`,
choisissez la carte « Arduino Uno », puis téléversez. Aucune bibliothèque n'est nécessaire.

Installez les dépendances Python (Python 3.8 ou plus récent) :

```
pip install -r requirements.txt
```

Sous Linux, votre utilisateur doit faire partie du groupe `dialout` pour ouvrir le port série
(`sudo usermod -aG dialout $USER`, puis déconnectez-vous et reconnectez-vous).

## 2. Lancer le moniteur

Branchez le gant, puis :

```
python monitor.py
```

Ouvrez http://127.0.0.1:5050 dans votre navigateur : la main 3D suit le gant. Laissez le moniteur tourner pendant
que vous travaillez.

Pas de gant sous la main ? `python monitor.py --simulate` invente des données, ce qui permet quand même d'écrire et
de tester votre code.

Un seul programme à la fois peut utiliser le port série : fermez d'abord le moniteur série de l'IDE Arduino.

### Calibrer

Dans la page web : tenez la main à plat et cliquez sur **Record flat hand**, puis fermez le poing et cliquez sur
**Record fist**. La calibration est enregistrée dans `calibration.json` et rechargée au prochain lancement.

**Zero heading** prend la direction actuelle de la main comme direction « avant » (la centrale inertielle n'a pas
de boussole, cette direction dérive donc lentement).

## 3. Lire les données depuis votre programme

Pendant que `monitor.py` tourne :

```python
from smart_glove import GloveClient

glove = GloveClient()

while True:
    state = glove.read()
    print(state["flex"]["index"], state["quaternion"])
```

* `glove.read()` attend le message suivant et le renvoie. Vous recevez tous les messages, 50 par seconde.
* `glove.latest()` renvoie le message le plus récent et saute les plus anciens. Utilisez-le si votre boucle tourne
  moins de 50 fois par seconde (par exemple si elle trace une courbe ou pilote un robot).

Voir `example_read.py`.

## 4. Les données

Le moniteur publie l'état du gant **50 fois par seconde** avec ZeroMQ (socket PUB sur `tcp://127.0.0.1:5556`), au
format JSON. Chaque message est un dictionnaire :

| Clé | Exemple | Signification |
|---|---|---|
| `time` | `1797514528.588` | heure du message, en secondes (temps Unix) |
| `flex` | `{"index": 0.02, "middle": 0.97, "ring": 1.05, "little": -0.03}` | doigts calibrés : **0 = main à plat, 1 = poing fermé**. Peut descendre un peu sous 0 ou dépasser 1 |
| `flex_raw` | `{"index": 11242, ...}` | valeurs brutes des capteurs (points du convertisseur, 125 µV par point). Elles diminuent quand le doigt se plie |
| `calibrated` | `true` | `false` tant que la main à plat et le poing n'ont pas été enregistrés tous les deux (des valeurs par défaut sont utilisées avant) |
| `calibration` | `{"flat": {...}, "fist": {...}}` | valeurs brutes enregistrées pour la main à plat et pour le poing : `flex = (flex_raw - flat) / (fist - flat)` |
| `accel` | `[0.01, -0.02, 0.99]` | accéléromètre, en g, dans les axes de la main |
| `gyro` | `[0.5, -1.2, 0.0]` | gyroscope, en degrés par seconde, dans les axes de la main |
| `quaternion` | `[0.99, 0.0, -0.14, 0.0]` | orientation de la main `[w, x, y, z]`, filtrée à partir de l'accéléromètre et du gyroscope |
| `connected` | `true` | l'Arduino est connecté |
| `message` | `"Connected to /dev/ttyACM0."` | état, en toutes lettres |
| `devices` | `{"flex": true, "imu": true}` | quelles puces du gant répondent |
| `rate` | `25` | nombre de mesures reçues du gant pendant la dernière seconde |
| `samples` | `1234` | nombre total de mesures reçues du gant |

Les noms des doigts dans les données : `index` (index), `middle` (majeur), `ring` (annulaire), `little`
(auriculaire).

**Axes de la main** : x pointe vers l'auriculaire, y vers le bout des doigts, z sort du dos de la main. Main à plat,
paume vers le bas, `accel` vaut environ `[0, 0, 1]`.

Le **quaternion** transforme les axes de la main en axes du monde (z vers le haut). Si vous préférez des angles :

```python
from smart_glove import euler_angles
roll, pitch, yaw = euler_angles(state["quaternion"])    # en degrés
```

Le gant mesure lui-même 25 fois par seconde ; le moniteur publie 50 fois par seconde, donc chaque mesure apparaît
dans deux messages consécutifs (`samples` ne change que quand la mesure est nouvelle).

Le pouce n'a pas de capteur monté : il n'apparaît pas dans les données.

## 5. Enregistrer et rejouer

Enregistrer 10 secondes de données dans `recording.jsonl` (le moniteur doit tourner) :

```
python example_record.py                     # 10 s dans recording.jsonl
python example_record.py wave.jsonl 30       # 30 s dans wave.jsonl
```

Le fichier contient un message par ligne, exactement tel qu'il a été publié. Pour le relire dans votre programme :

```python
from smart_glove import load_recording

states = load_recording("recording.jsonl")    # une liste de messages
print(states[0]["flex"])
```

Voir `example_replay.py`. Pour regarder un enregistrement en 3D (en boucle, avec lecture, pause et curseur de
temps) :

```
python replay_viewer.py recording.jsonl
```

puis ouvrez http://127.0.0.1:5051. Il peut tourner en même temps que le moniteur.

## Options

```
python monitor.py --port /dev/ttyACM0    # choisir le port série (COM3 sous Windows)
python monitor.py --host 0.0.0.0         # rendre la page et les données accessibles aux autres ordinateurs
python monitor.py --http-port 8000 --zmq-port 6000
python monitor.py --imu-axes -y,x,z      # si la centrale inertielle est montée autrement (voir ci-dessous)
```

Depuis un autre ordinateur : `GloveClient(host="192.168.1.20")`.

**Axes de la centrale inertielle** : main à plat, paume vers le bas, `accel` doit valoir environ `[0, 0, +1]` ;
doigts vers le haut, `[0, +1, 0]` ; pouce vers le haut, `[-1, 0, 0]`. Sinon, `--imu-axes` indique quel axe de la
centrale (avec son signe) est aligné avec chaque axe x, y, z de la main.

## Firmware

L'Uno lit deux convertisseurs ADS1115 (0x48 : index, majeur, annulaire, auriculaire ; 0x49 : pouce, non monté) et
une centrale inertielle LSM6DSOX (0x6A) en I2C, et envoie des lignes de texte sur le port série USB à 115200 bauds,
25 fois par seconde :

```
# smart_glove 1 rate=25 flex_uV_per_lsb=125 accel_ug_per_lsb=122 gyro_udps_per_lsb=70000
S,1,1,1
D,123456,20013,19987,20110,12790,12811,-52,113,8190,3,-7,1
```

* `#` : identité et échelle des valeurs brutes, envoyée au démarrage et dès que l'ordinateur envoie un octet.
* `S,<0x48>,<0x49>,<imu>` : quelles puces répondent (1 ou 0).
* `D,<ms>,<index>,<majeur>,<annulaire>,<auriculaire>,<pouce>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>` : mesures brutes.

Câblage : le câble Grove de la carte du gant sur un port I2C d'un shield Grove (interrupteur sur 5 V), ou bien SCL
sur A5, SDA sur A4, 5V et GND.
