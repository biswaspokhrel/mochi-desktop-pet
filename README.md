# 🐱 Mochi, a desktop pet

A tiny kitten that lives at the edges of your screen. It naps, chases butterflies, says kind things and reminds you to take care of yourself.

![Mochi and its toys](docs/preview.png)

## Features

- Stays at the left and right edges, out of your way
- Dresses for your weather and for holidays
- Chases butterflies, flowers, fish and cookies once a minute
- Meows, purrs, snores and chats: sweet messages, jokes, cat facts and silly thoughts
- Reminders to drink water, stretch and study, with snooze
- Feed it, pat it and play with it
- Focus mode: stays in the corner with no chatter or random noises
- Starts automatically when you log in

## Install on Windows

No Python needed. Works on Windows 10 and 11 (64-bit).

1. Open the **Releases** section of this GitHub page and download **`Mochi.exe`**.
2. Move it somewhere permanent, such as `Documents`.
3. Double-click it, and choose **Yes** if you want it to start when you log in.

The app is not code-signed, so Windows and Edge may warn you. Only continue if you trust this project:

- **Edge says it "isn't commonly downloaded":** don't press Delete. Open the arrow beside Delete and choose **Keep anyway**.
- **"Windows protected your PC":** click **More info > Run anyway**.

To uninstall, right-click Mochi, untick **Start when I log in**, choose **Quit**, then delete `Mochi.exe`. If you move the file, tick that option again.

### Run from source instead

Install [Python 3.10 or newer](https://www.python.org/downloads/) with **Add python.exe to PATH** ticked, click **Code > Download ZIP**, extract it, and double-click `install.bat`. Use `start.bat` to start it again and `uninstall.bat` to turn auto-start off.

## Your name

On first start Mochi asks what to call you, then uses it in sweet messages. Change it in **Settings**. The name is saved only on your computer. In Focus mode he stays quiet.

## Real Madrid match day

Turn on **Madrid match day** in Settings. Mochi checks ESPN's public fixture list every six hours and wears a white match shirt from 24 hours before kick-off until the game ends. The shirt carries number 10 with Mochi's own paw badge. While he is wearing it he juggles and dribbles a ball, waves a scarf, celebrates goals and cheers "Hala Madrid". He reminds you a day before, an hour before and at kick-off, with **Done** and **Snooze** buttons. Five minutes after the laptop is opened or woken, a match card shows the teams, competition, stadium, Nepal time and a live countdown (not in focus mode). Set the **Volume** slider in Settings, or turn **Sounds** off to keep him quiet. **Preview** shows the match day animations for two minutes on any day. A built-in list is the backup if ESPN can't be reached.

## Activities

Left alone, Mochi walks, naps, grooms, chases toys and picks from playing with yarn, stretching, rolling over, loafing, peeking out of a box, dancing, reading and drinking milk. **Feed** him and he eats from his bowl. In Focus mode he stays in the corner, sleeping or reading.

## Weather, seasons and festivals

In **Settings**, press **Set city**. Mochi sends the city name to [Open-Meteo](https://open-meteo.com/) once, then asks for the weather at that place every 30 minutes. Leave the box empty to turn it off.

Season and festival outfits follow your computer's date and work offline:

- **Seasons:** flowers in spring, a sun hat in summer, a leaf in autumn and a beanie and scarf in winter.
- **Festivals:** Dashain, Tihar, Holi, Teej, Nepali New Year, Christmas, New Year, Valentine's Day and Halloween.

Nepali festival dates are built in for 2027 and 2028. Some are still expected dates, so check them against the official calendar.

Weather data by Open-Meteo.com (CC BY 4.0).

## Updates

The downloaded `Mochi.exe` checks GitHub for a new release at startup and once a day. Choose **Yes** to download it and restart, or use **Check for updates** in the menu. Settings are kept. Versions before 1.3.0 need one manual update.

## How to use

| Action | What happens |
|---|---|
| Click | Pat Mochi |
| Drag | Move it; it settles on the nearest side |
| Right-click | Focus mode, feed, play, pat, nap, settings, update, quit |

You can also open the menu from the tray icon near the clock.

### Reminders

In the menu, open **Settings**, press **+**, then enter:

- a time such as `21:30` for a daily reminder, or
- a number such as `30` to repeat every 30 minutes.

Settings are saved in `.desktop_pet.json` in your user folder.

## If it does not start at login

Open `mochi.log` in your user folder. A new `Starting from` line after you sign in means Windows did launch Mochi. No new line means it did not: check **Task Manager > Startup apps**.

## Customise

Edit `desktop_pet.py`:

- `SWEET`, `THOUGHTS`, `JOKES`, `FACTS`: what Mochi says
- `TALK_EVERY`, `NOISE_EVERY`: how often it talks and makes noise
- `SIZES`: the size options

## Other systems

The code also has Linux and macOS support:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python desktop_pet.py --install
.venv/bin/python desktop_pet.py
```

Ubuntu also needs `sudo apt install python3-venv libxcb-cursor0`.

## Sound credits

The meows are CC0 recordings from freesound.org by peridactyloptrix and tuberatanka, taken from the [ESC-50](https://github.com/karolpiczak/ESC-50) collection. The cheer was made with the [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) speech model (Apache 2.0).

## License

[MIT](LICENSE)
