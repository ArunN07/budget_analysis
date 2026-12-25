# Run the app in the cloud with Docker

Everything needed to open the app from anywhere: the server, the network, the settings, and the steps. To run it only on your own Mac, follow the [Mac guide](DOCKER_MAC.md).

| | Reach it from | You need |
|---|---|---|
| **A. Public HTTPS** (sections 1 to 6) | Any browser, also a phone | A domain name and the login |
| **B. SSH tunnel** (section 7) | A computer with your SSH key | Only SSH. Nothing is public, so this is the safer choice |

## 1. Configuration at a glance

### Server

| Setting | Value |
|---|---|
| Type | One Linux virtual machine (VM). See the note below for other services |
| System | Ubuntu 24.04 LTS |
| Size | 2 CPUs and 4 GB of memory |
| Chip | x86-64 (Intel, AMD) or ARM64. The image is built on the server, so both work |
| Disk | 30 GB, encrypted |
| Address | A fixed (static) public IP address |

Why 4 GB: with 23,000 invented payments on a Windows computer, the app needed about 70 MB when idle, 1.4 GB during one full PDF export, and 2.7 GB during two at once. Linux can differ a little.

| Provider | Size to start with | Firewall is called | Fixed address is called |
|---|---|---|---|
| Azure | `Standard_B2s` | Network security group | Static public IP |
| AWS | `t3.medium` | Security group | Elastic IP |
| Google Cloud | `e2-medium` | VPC firewall rule | Static external IP |

Services that run containers without a VM (Azure Container Apps, AWS Fargate, Google Cloud Run) do not fit as they are. The app keeps its data in files and its sessions in memory, so it needs a permanent disk and exactly one copy that is always on.

### Free offers (checked in December 2026)

A full PDF export needs about 1.4 GB, so a server with 1 GB is too small for it. Terms change: read the provider's page before you sign up.

| Provider | Free for new customers | Fits this app? |
|---|---|---|
| Google Cloud | $300 for 90 days. Then one `e2-micro` (1 GB) in three US regions; its public address costs a few dollars a month | Yes, for 90 days with `e2-medium` |
| AWS | $100 at sign-up and up to $100 more for small tasks, for at most 6 months | Yes, until the credit is used up, with `c7i-flex.large` (4 GB) |
| Azure | $200 for 30 days. Then a 1 GB VM for 12 months | Yes, for 30 days with `Standard_B2s` |
| Oracle Cloud | No end date: an ARM server with 2 CPUs and 12 GB (`VM.Standard.A1.Flex`) | Yes. Oracle may take back servers that are idle, so keep backups |

- All of them ask for a payment card. **Set a budget alert on the first day**, and delete the server, its disk, and its fixed address when you stop.
- On Google Cloud, do not upgrade to a paid account if you want to be sure that nothing is charged after the trial.
- A free subdomain, for example from [Duck DNS](https://www.duckdns.org/), works instead of a domain of your own. Option B needs no domain at all.

### Network

| Port | Open to | Why |
|---|---|---|
| 22 | Your own IP address only | SSH |
| 80 | Everybody | Certificate checks, and the redirect to HTTPS |
| 443 | Everybody | The app over HTTPS |
| 8050 | **Nobody** | The app without HTTPS |

Set this in the firewall of the cloud provider. Docker opens its ports past `ufw` on the server, so `ufw` alone does not protect them.

### Domain

| Type | Name | Value |
|---|---|---|
| `A` | `budget` (for `budget.example.com`) | The fixed IP address of the server |

### Files

| File | What it does | Change it? |
|---|---|---|
| `Dockerfile` | Builds the app with Python and Chromium | No |
| `compose.yaml` | Runs the app, on the server itself only | No |
| `compose.cloud.yaml` | Adds HTTPS, and requires the login | No |
| `Caddyfile` | HTTPS certificate and security headers | No |
| `.env` | Passwords and settings. Only on the server, never in git | **Yes, section 4** |
| `data/` | Your ledger and settings. Only on the server, never in git | Copied in section 5 |

## 2. Install Docker on the server

```bash
ssh your-user@SERVER_IP
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
exit
```

Sign in again so that the new group counts, and check that Compose is 2.24 or newer:

```bash
docker compose version
```

## 3. Get the code and create the data folder

```bash
git clone https://github.com/ArunN07/budget_analysis.git
cd budget_analysis
mkdir data && sudo chown 10001:10001 data && sudo chmod 700 data
```

A private repository asks for a sign-in: use a read-only deploy key or a token, not your GitHub password. The app runs as user 10001 in the container, which is why the folder must belong to that number.

## 4. Create `.env` on the server

Create it on the server from [env-cloud.txt](env-cloud.txt), and do not send it by mail or chat. `umask 077` makes the file readable by you only:

```bash
umask 077
cp -n docs/env-cloud.txt .env
docker compose build
docker compose run --rm budget-analysis python -m app.auth
nano .env
```

The `app.auth` command asks for a login password (at least 12 characters, used nowhere else) and prints one line. In `nano`, the file should then contain:

```ini
# Only for BudgetPulse sync. Keep the single quotes: Docker reads $ as a variable.
BUDGETPULSE_EMAIL='you@example.com'
BUDGETPULSE_PASSWORD='your BudgetPulse password'

# The complete line that app.auth printed
BUDGET_PASSWORD_HASH=scrypt:...

# Your domain, without https://
BUDGET_PUBLIC_HOST=budget.example.com

BUDGET_DOCKER_TIMEZONE=Asia/Kolkata

# Lets every "docker compose" command use both files
COMPOSE_FILE=compose.yaml:compose.cloud.yaml
```

Remove or comment out every `BUDGET_..._PATH` and `BUDGET_DATA_DIR` line: such folders do not exist inside the container.

How to look after this file:

- **After every change**, run `docker compose up -d --force-recreate`. `docker compose restart` does not read the file again.
- Each computer has its own `.env`. Use a different login password for the cloud than at home.
- Keep a copy of the values in a password manager, not in git, mail, or a cloud drive.
- The file is not part of the image. Anybody who may use Docker on the server can still read the values, so give nobody else access. `docker compose config` and `docker inspect` print them: do not share that output.

## 5. Start, check, and only then copy your data

```bash
docker compose up --build -d
docker compose ps
```

Wait until the app is `healthy`. **Before** real data is on the server, check from another computer or phone:

1. `https://budget.example.com` shows the sign-in page, with a valid certificate.
2. `https://budget.example.com/api/meta` answers `Please sign in.`
3. `http://SERVER_IP:8050` does not open.
4. After signing in, load a file from `examples/` on the Settings page and export a PDF.

Then copy your data. First stop the app on **both** computers, so that no file changes meanwhile. On the server, `docker compose down`. On your Mac, in the project folder:

```bash
tar -cz data | ssh your-user@SERVER_IP "sudo tar -xz -C budget_analysis && sudo chown -R 10001:10001 budget_analysis/data"
```

This replaces files with the same name on the server. Then run `docker compose up -d` on the server and compare the totals. From now on, use only one of the two copies, because they do not update each other.

## 6. Everyday use

| You want to | Command on the server, in `budget_analysis` |
|---|---|
| Install new code | `git pull`, then `docker compose up --build -d` |
| Use a changed `.env` | `docker compose up -d --force-recreate` |
| See messages and wrong sign-ins | `docker compose logs --tail 100` |
| See the memory in use | `docker stats --no-stream` |
| Stop (data and `.env` stay) | `docker compose down` |
| Install security updates | `sudo apt update && sudo apt upgrade -y`, then `docker compose build --pull`, `docker compose pull caddy`, and `docker compose up -d` |

**Backup**, from your Mac, for example every week. The file contains your finances, so keep it on an encrypted disk:

```bash
ssh your-user@SERVER_IP "sudo tar -cz -C budget_analysis data" > ~/budget-backup-$(date +%F).tgz
```

**The login**

- Every page, file, and API address needs it, except the sign-in page. The app does not start with a public address and no login.
- A session ends after 12 hours, with **⚙ → Sign Out**, or when the container restarts.
- After 5 wrong passwords, that address must wait 15 minutes.
- Forgotten password: run the `app.auth` command again, replace the line in `.env`, and recreate the container.
- There is one password and no second factor. If you want one, use option B, a VPN, or an identity-aware proxy in front.

**If something does not work**

| What you see | What to do |
|---|---|
| No certificate, or the browser warns | The domain must point to the server, and ports 80 and 443 must be open. See `docker compose logs caddy` |
| `Unknown host.` | `BUDGET_PUBLIC_HOST` is not exactly the domain in the address bar |
| `Set BUDGET_PUBLIC_HOST in .env` or `Create it with ...` | A line is missing in `.env`. To create the hash, comment out `COMPOSE_FILE` first |
| `Permission denied` for `/app/data` | `sudo chown -R 10001:10001 data` |
| The container restarts during a PDF export | Export one report at a time. Or set `BUDGET_DOCKER_MEMORY_LIMIT=3g` in `.env` and recreate it |

## 7. Option B: SSH tunnel, with nothing public

Do sections 2 to 5 without a domain, without `BUDGET_PUBLIC_HOST` and `COMPOSE_FILE` in `.env`, and open only port 22. On your own computer:

```bash
ssh -N -L 8050:127.0.0.1:8050 your-user@SERVER_IP
```

Keep that window open and browse to **http://127.0.0.1:8050**. SSH encrypts everything on the way. The login is optional here and recommended. If port 8050 is taken on your computer, use another one: `-L 9000:127.0.0.1:8050`.

## 8. What was tested

The login, the host check, and PDF and PNG exports were tested with a real server and browser, with the headers a proxy sends. The image, both Compose files, and the Caddyfile have **not** been run with Docker yet. That is why section 5 checks everything before your data is on the server.
