# Run the app with Docker on a Mac

The same files and steps work on **Apple Silicon (M1 and newer) and Intel** Macs. The app then runs at **http://127.0.0.1:8050**, and only this Mac can open it. For access over the internet, see [Run the app in the cloud with Docker](DOCKER_DEPLOYMENT.md).

You do not have to change any code. The only file you edit is `.env`.

## 1. Prepare the Mac (once)

1. Install [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/). This is the only step that differs. Run `uname -m` in Terminal: `arm64` means the **Apple silicon** download, `x86_64` means the **Intel chip** download.
2. Start Docker Desktop. In **Settings → Resources**, give it at least **4 GB** of memory. The app may use up to 2 GB, and PDF export needs the most.
3. Check it in Terminal. Compose must be 2.24 or newer:

   ```bash
   docker version
   docker compose version
   ```

## 2. Get the code

```bash
cd path/to/budget_analysis     # your project folder
git pull
ls Dockerfile compose.yaml app/auth.py
```

If `ls` does not find a file, the newest code was not pushed from the other computer yet.

## 3. Check your data

`git` never contains `data/` and `.env`, because they are private.

- **The app already ran on this Mac:** your data is in `data/`. Make a copy outside the project first:

  ```bash
  cp -R data ~/budget-data-backup-$(date +%F)
  ```

- **New on this Mac:** copy the `data` folder from the other computer yourself, for example with a USB stick. Or start empty with `mkdir -p data`, then sync or load a file in the app. A sync brings back the payments, but not your settings, such as goals and categories. Those are only in `data/`.

## 4. Fill in `.env`

Create it if it does not exist. [env-mac.txt](env-mac.txt) has the right lines for a Mac, and this does not overwrite an existing file:

```bash
cp -n docs/env-mac.txt .env
chmod 600 .env
nano .env
```

If the app already ran on this Mac, the file exists with your BudgetPulse sign-in. Then only the time zone is missing: `printf '\nBUDGET_DOCKER_TIMEZONE=Asia/Kolkata\n' >> .env`

Set these values. A line that starts with `#` is ignored, so remove the `#`. Save with **Ctrl+O**, **Enter**, and leave with **Ctrl+X**.

| Line | What to do |
|---|---|
| `BUDGETPULSE_EMAIL`, `BUDGETPULSE_PASSWORD` | Only for BudgetPulse sync. Put the password in single quotes, such as `'my$pass'`, because Docker reads `$` as a variable |
| `BUDGET_DOCKER_TIMEZONE=Asia/Kolkata` | Add it. Otherwise the app uses UTC to decide which month is the current one |
| `BUDGET_PUBLIC_HOST`, `COMPOSE_FILE` | Leave them out on the Mac. They are for the cloud |
| `BUDGET_DATA_DIR` and other `..._PATH` lines | Leave them out. A folder of your Mac does not exist inside the container |

How to look after this file:

- It stays beside `compose.yaml` on your Mac. Docker reads it when it **creates** the container and does not put it into the image. After every change, run `docker compose up -d --force-recreate`; `docker compose restart` is not enough.
- The normal app (`run_app.command`) reads the same file, so one `.env` serves both.
- Every computer has its own `.env`. It is never in git, so do not add it by force, and do not send it by mail or chat. Keep a copy of the values in a password manager.
- `docker compose config` and `docker inspect` print your passwords. Do not share that output.

## 5. Build the app and set the login password

```bash
docker compose build
docker compose run --rm budget-analysis python -m app.auth
```

The first build takes several minutes, because it downloads Chromium. The second command asks for a password of at least 12 characters, and shows nothing while you type. It then prints one line that starts with `BUDGET_PASSWORD_HASH=`. Open `nano .env` again and put that whole line in place of the old `BUDGET_PASSWORD_HASH` line.

If `uv` is installed on the Mac (it is, if `run_app.command` works), `uv run python -m app.auth` is easier: it saves the line for you.

## 6. Start it

First stop the normal app if it runs (**Ctrl+C** in its window). Never run both at once: they use the same port and the same `data` folder.

```bash
docker compose up -d
docker compose ps
```

Wait until the status says **healthy**, which can take a minute. Then open **http://127.0.0.1:8050**.

## 7. Check that everything works

1. The login is on. This must print `303`; `200` means that it is off:

   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8050/
   ```

2. Sign in. Your totals are the same as before.
3. **⚙ → Export Full PDF** downloads a report with charts.
4. The app was built for the chip of this Mac. This prints `aarch64` on Apple Silicon and `x86_64` on Intel:

   ```bash
   docker compose exec budget-analysis uname -m
   ```

5. Your data survives a new container. Run this, sign in again, and look at the totals:

   ```bash
   docker compose up -d --force-recreate
   ```

## Everyday use

Run these in the project folder.

| You want to | Command |
|---|---|
| Stop the app (your data stays) | `docker compose down` |
| Start it | `docker compose up -d` |
| See messages and errors | `docker compose logs --tail 50` |
| See the memory it uses | `docker stats --no-stream` |
| Install new code | `git pull`, then `docker compose up --build -d` |
| Use a changed `.env` | `docker compose up -d --force-recreate` |
| Change the password | Step 5 again, replace the old line, then `docker compose up -d --force-recreate` |

The app starts together with Docker Desktop, unless you stopped it with `docker compose down`. You sign in again after every restart.

## If something does not work

| What you see | What to do |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker Desktop and wait until it is ready |
| The app is very slow, a warning mentions `platform`, or step 7.4 shows the other chip | The image is for the other chip. Do not copy images between computers. Run `unset DOCKER_DEFAULT_PLATFORM`, then `docker compose build --no-cache --pull` and `docker compose up -d` |
| `port is already allocated` or `address already in use` | The normal app still runs. Find it with `lsof -nP -iTCP:8050 -sTCP:LISTEN` and stop it |
| No password is asked | `BUDGET_PASSWORD_HASH` is missing in `.env`, has a `#` in front, or the container was not recreated |
| `BUDGET_PASSWORD_HASH is not valid` in the logs | The line was not copied completely. Do step 5 again |
| `BUDGET_PUBLIC_HOST needs a login` in the logs | Remove `BUDGET_PUBLIC_HOST` from `.env` |
| `Permission denied` for `/app/data` in the logs | Keep the project inside your home folder, and allow it in Docker Desktop under **Settings → Resources → File sharing** |
| PDF export fails, or the container restarts during it | Export one report at a time: a full report needs about 1.4 GB. If it still fails, add `BUDGET_DOCKER_MEMORY_LIMIT=4g` to `.env`, give Docker Desktop at least 6 GB, and recreate the container |
| Sync says the login failed, although the password is right | Put `BUDGETPULSE_PASSWORD` in single quotes and recreate the container |
| You want to go back | `docker compose down`, then start `run_app.command` as before. It uses the same data |
