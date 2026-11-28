# Expense Splitter: AWS deployment guide from A to Z

[Project overview](../README.md) · [Technical guide](TECHNICAL_GUIDE.md)

Written: 28 November 2026. Target: a small public demo or portfolio API, funded by up to $200 of AWS credits over six months.

This guide deploys the existing FastAPI application and PostgreSQL 16 with Docker Compose on one Ubuntu EC2 instance. Caddy handles HTTPS. It includes account setup, runnable configuration, migrations, backups, recovery, updates, and teardown. It does not create AWS resources merely by being saved in this repository.

Commands marked **Windows PowerShell** run on your computer. All other shell blocks marked `bash` run inside the Ubuntu server over SSH, unless explicitly described as a local validation step. Run sections in order for the first deployment. Replace every placeholder before executing a command. Do not paste Markdown fences into your terminal.

## A. Architecture and limits

```text
Browser / API client
        |
        | HTTPS, TCP 443
        v
One Ubuntu EC2 instance, with a static Elastic IP
  Caddy container ----> FastAPI container ----> PostgreSQL 16 container
  public 80/443         private port 8000       private port 5432
                                                    |
                                              Docker volume
                                                    |
                                    Scheduled pg_dump -> private S3 bucket
```

The database and API have no publicly published ports. SSH is restricted to your own IP. PostgreSQL backups leave the server so losing the EC2 disk does not also lose every backup.

This is a single-server deployment: server maintenance and failures can cause downtime. It has no automatic failover or point-in-time database recovery. The daily backup schedule gives a nominal recovery point of up to 24 hours, provided backups succeed. Start here for learning; consider a managed database and redundancy when real-user availability requires them.

## B. Budget and credit rules

Illustrative monthly estimate: Linux `t3.small` in Northern Virginia, 730 hours, one IPv4 address, and 20 GB gp3 storage.

| Item | Planning amount/month |
|---|---:|
| EC2 `t3.small`, 2 vCPU / 2 GiB | About $15.26 at $0.0209/hour |
| One public IPv4 address | About $3.65 at $0.005/hour |
| 20 GB gp3 | About $1.60 where storage is $0.08/GB-month |
| Base estimate | About $20.51 |
| Working budget including small backups/logs | $25–30 |

These are estimates before tax and extra usage, not a quotation for Mumbai. Check the selected region in the calculator before launch. Domain registration, unusual traffic, snapshots, and CPU surplus can increase spending. Sources: [EC2 T3 prices](https://aws.amazon.com/ec2/instance-types/t3/), [IPv4 prices](https://aws.amazon.com/vpc/pricing/), [EBS prices](https://aws.amazon.com/ebs/pricing/).

The Free account plan ends after six months or credit exhaustion, whichever comes first. It closes if you do not upgrade. A Paid account plan can charge for usage beyond credits and for ineligible services. Verify your actual credit balance, eligible services, and expiry in Billing; do not assume the entire $200 has already been earned. See [AWS account-plan rules](https://docs.aws.amazon.com/us_en/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

Use one server, one region, one public IP, and a small private backup bucket. This guide does not require RDS, a load balancer, a NAT gateway, EKS, or Route 53. A domain can use its existing DNS provider.

## C. Prepare the AWS account

1. Enable MFA on the root account and keep recovery details current.
2. Use a separate administrator identity for daily console work, with MFA. Do not create root access keys.
3. Open Billing, confirm your account plan, remaining credits, and expiration dates. Set a calendar reminder before the six-month deadline.
4. Create a monthly **cost budget** of $25 or $30, with actual-spend alerts at 50%, 80%, and 100%, and a forecast alert. Confirm the email subscription if requested.
5. Configure the budget to observe costs before promotional credits where the budget options allow it; a fully credited bill can otherwise hide underlying consumption. Check both gross usage and remaining credits weekly.
6. Tag resources consistently: `Project=expense-splitter`, `Environment=demo`, and an owner tag.

Budget alerts are notifications, not a hard spending cap, and billing data is delayed. See [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html).

## D. Choose a region and record your values

Use Mumbai (`ap-south-1`) for users primarily in India, or Northern Virginia (`us-east-1`) if price and learning matter more than latency. Keep EC2, its disk, and the backup bucket in the same region. Recalculate the budget for that region.

Record these values privately:

| Value | Example / purpose |
|---|---|
| Region | `ap-south-1` |
| Instance name | `expense-splitter-demo` |
| SSH key file | `expense-splitter.pem` |
| Domain | `api.example.com`, replaced with a hostname you control |
| Backup bucket | `expense-splitter-backups-YOUR-UNIQUE-SUFFIX` |
| Repository | `https://github.com/Keval2609/Expense-Splitter.git` |
| Deployment directory | `/opt/expense-splitter` |

A hostname and working DNS are required for this guide's public HTTPS path. Domain registration is a separate purchase; it is not assumed to be covered by credits.

## E. Launch EC2

In EC2, choose **Launch instance**:

| Setting | Choice |
|---|---|
| AMI | Official Canonical Ubuntu Server 24.04 LTS, x86_64 |
| Instance type | `t3.small` |
| Key pair | Create an RSA `.pem` key and download it once |
| Network | Default VPC, public subnet with an Internet Gateway route |
| Auto-assign public IP | Enable for initial access; replace with one Elastic IP later |
| Root disk | 20 GB gp3, encrypted |
| Metadata | Require IMDSv2; keep hop limit 1 for host-only role access |
| Shutdown behavior | Stop |
| Tags | Project / environment / owner |

Confirm that the selected instance is available under your account plan. A “Free tier eligible” label does not mean credit-based usage has no cost. See [EC2 Free Tier eligibility](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html).

For predictable demo spending, set the instance's CPU credit specification to **Standard**, rather than Unlimited, if available. Exhausting CPU credits then reduces CPU performance rather than buying surplus CPU credits. Build/install tasks may be slower on a fresh instance. See [burstable instance Standard mode](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-performance-instances-standard-mode.html).

Avoid putting passwords or tokens in EC2 user data; it is not a secret store. See [AWS metadata and user-data guidance](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-metadata.html).

## F. Configure networking, static IP, and DNS

Create a security group with these inbound rules:

| Protocol/port | Source | Purpose |
|---|---|---|
| TCP 22 | Your public IPv4 `/32` | SSH administration |
| TCP 80 | `0.0.0.0/0` | HTTPS redirects and certificate validation |
| TCP 443 | `0.0.0.0/0` | Public API over HTTPS |

Keep outbound access enabled for package downloads, certificate issuance, and S3. Do not add inbound rules for 8000, 5432, or 5433. Do not add IPv6 DNS or inbound rules unless you configure IPv6 end to end.

In EC2 > Elastic IPs, allocate **one** address and associate it with this instance. Record it. The original automatically assigned public IP is replaced; do not retain extra idle Elastic IPs. Elastic IPs are billed even when idle. See [Elastic IP behavior and charges](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/elastic-ip-addresses-eip.html).

At your DNS provider, create an `A` record from `api.example.com` to the Elastic IP. Initially use DNS-only mode if the provider offers a reverse proxy. Remove an obsolete `AAAA` record if the server has no working IPv6 path.

**Windows PowerShell:**

```powershell
Resolve-DnsName api.example.com -Type A
```

Expected: the address you associated. DNS propagation may take time.

## G. Connect from Windows

Store the key outside the repository. Set its permissions so only your Windows user can read it. OpenSSH rejects keys with overly broad permissions.

**Windows PowerShell; edit the first two values:**

```powershell
$DeploymentKey = "$env:USERPROFILE\.ssh\expense-splitter.pem"
$DeploymentAddress = "YOUR_ELASTIC_IP"
icacls $DeploymentKey /inheritance:r
icacls $DeploymentKey /grant:r "$($env:USERNAME):(R)"
ssh -i $DeploymentKey "ubuntu@$DeploymentAddress"
```

Check the host fingerprint using the EC2 connection information before accepting an unfamiliar server. Ubuntu AMIs use the `ubuntu` login. If SSH times out, check the security group's SSH source against your current public IP.

## H. Install system packages and Docker

**Ubuntu server:**

```bash
sudo apt-get update
sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl git openssl unzip dnsutils
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
```

Add Docker's package repository:

```bash
sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

These commands follow the [official Ubuntu Docker installation](https://docs.docker.com/engine/install/ubuntu/). The guide uses `sudo docker` rather than giving the login user unrestricted Docker-group access. If a reboot is required after system updates, reboot now and reconnect.

Optional, if builds run out of memory: create 1 GiB of swap on the encrypted root disk, provided `/swapfile` does not already exist:

```bash
test ! -e /swapfile
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

Run the first check separately and stop if it fails. Swap is a small memory-pressure buffer, not a substitute for capacity.

## I. Copy the project to the server

Push the reviewed application changes to your remote repository before deploying. The deployment uses what GitHub contains, not uncommitted files in your Windows workspace. Make sure CI passes.

```bash
sudo install -d -o ubuntu -g ubuntu /opt/expense-splitter
git clone https://github.com/Keval2609/Expense-Splitter.git /opt/expense-splitter
cd /opt/expense-splitter
git status --short
git rev-parse HEAD
```

If the repository is private, use a read-only deploy key or short-lived GitHub authentication. Do not place a token inside the clone URL or a committed file. Do not clone over an existing nonempty deployment directory.

The existing `docker-compose.yml` is a development file with published database ports and a test JWT secret. Every production command below explicitly uses `compose.production.yaml` instead.

## J. Create production secrets and Docker build exclusions

Create the environment file **once**, on the server. This generates URL-safe hexadecimal passwords without printing them. Run from `/opt/expense-splitter`:

```bash
test ! -e .env.production
umask 077
cat > .env.production <<EOF
DOMAIN=api.example.com
POSTGRES_PASSWORD=$(openssl rand -hex 32)
APP_DB_PASSWORD=$(openssl rand -hex 32)
JWT_SECRET=$(openssl rand -hex 48)
ENVIRONMENT=production
ACCESS_TOKEN_EXPIRE_MINUTES=30
EOF
chmod 600 .env.production
```

Run the existence check separately and stop if the file already exists. Edit only the `DOMAIN` value using `nano .env.production`. Do not regenerate a deployed database's passwords by rerunning this block. Save an encrypted copy of the file in your password manager; losing it complicates recovery.

The repository currently ignores `.env.*`. Confirm before creating any commit:

```bash
git check-ignore .env.production
```

Create `.dockerignore` before building. Git ignore rules alone do not protect Docker's build context:

```bash
cat > .dockerignore <<'EOF'
.git
.env
.env.*
.venv
venv
**/__pycache__
**/*.pyc
.pytest_cache
.hypothesis
.ruff_cache
.agents
.codex
.aws
.ssh
*.pem
*.key
*.db
*.sqlite3
*.dump
*.log
doc
docs
tests
load_tests
perf
backups
EOF
```

Only nonsecret production templates belong in source control. `.env.production`, private keys, and database dumps must remain excluded. The guide's files are created on the server; saving this guide does not create them locally.

## K. Create a production Dockerfile

Create `Dockerfile.production`:

```bash
cat > Dockerfile.production <<'EOF'
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
EOF
```

Only runtime source and migrations are copied. The API process runs as a non-root user. One worker limits memory consumption and per-process connection pools for this demo. Forwarded headers are trusted because the API has no published host port and only the controlled Docker services share its network; revisit that trust setting if you change the topology.

The lock file controls application dependencies. The base image, uv installer, and image tags below remain updateable. For repeatable releases, record the tested versions and pin their image digests/tool versions after the initial deployment. Do not change Python or PostgreSQL major versions as a routine patch update.

## L. Create Compose, database initialization, and Caddy files

Create an initialization script so the API database role is not a PostgreSQL superuser:

```bash
mkdir -p deploy
cat > deploy/01-create-app.sh <<'EOF'
#!/bin/bash
set -euo pipefail
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=ON_ERROR_STOP=1 --set=app_password="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE expense_app LOGIN PASSWORD :'app_password';
ALTER DATABASE expense_splitter OWNER TO expense_app;
CREATE EXTENSION IF NOT EXISTS citext;
GRANT USAGE, CREATE ON SCHEMA public TO expense_app;
SQL
EOF
chmod 644 deploy/01-create-app.sh
```

This initialization runs only on an empty PostgreSQL data volume. The PostgreSQL image sources non-executable `.sh` initialization files. The API connects as `expense_app`, which owns the application database; migrations can create tables. The bootstrap administrator pre-creates `citext`, required by the current email schema.

Create `compose.production.yaml`:

```bash
cat > compose.production.yaml <<'EOF'
name: expense-splitter-prod

x-logging: &logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"

services:
  db:
    image: postgres:16
    restart: unless-stopped
    mem_limit: 768m
    environment:
      POSTGRES_USER: postgres
      POSTGRES_DB: expense_splitter
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?required}
      APP_DB_PASSWORD: ${APP_DB_PASSWORD:?required}
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./deploy/01-create-app.sh:/docker-entrypoint-initdb.d/01-create-app.sh:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres -d expense_splitter"]
      interval: 10s
      timeout: 5s
      retries: 12
      start_period: 20s
    logging: *logging

  api:
    image: expense-splitter:current
    build:
      context: .
      dockerfile: Dockerfile.production
    restart: unless-stopped
    mem_limit: 512m
    environment:
      DATABASE_URL: postgresql+psycopg://expense_app:${APP_DB_PASSWORD:?required}@db:5432/expense_splitter
      JWT_SECRET: ${JWT_SECRET:?required}
      ENVIRONMENT: ${ENVIRONMENT:-production}
      ACCESS_TOKEN_EXPIRE_MINUTES: ${ACCESS_TOKEN_EXPIRE_MINUTES:-30}
    depends_on:
      db:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ready', timeout=4)"]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 20s
    logging: *logging

  caddy:
    image: caddy:2
    restart: unless-stopped
    mem_limit: 128m
    ports:
      - "80:80"
      - "443:443"
    environment:
      DOMAIN: ${DOMAIN:?required}
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      api:
        condition: service_healthy
    logging: *logging

volumes:
  postgres_data:
  caddy_data:
  caddy_config:
EOF

cat > Caddyfile <<'EOF'
{$DOMAIN} {
    encode gzip
    reverse_proxy api:8000
}
EOF
```

The shared Compose network carries database traffic internally. Database health checks confirm PostgreSQL accepts connections; API `/ready` checks actual application database access. Docker marks unhealthy containers but does not automatically restart a running process solely because it is unhealthy.

The service-level `mem_limit` settings cap PostgreSQL at 768 MiB, the API at 512 MiB, and Caddy at 128 MiB. Their combined 1408 MiB leaves about 640 MiB of a 2 GiB instance for the host and other work. These are starting limits for a small demo, not measured capacity guarantees. Watch `docker stats`, host memory, swap, and OOM events; reaching a limit can kill a container process. Swap behavior is controlled separately, and memory ceilings do not reserve CPU or guarantee availability.

These limits apply to running service containers, **not Docker image builds**. A build can still exhaust host memory. If an update build causes memory pressure, schedule downtime and stop the API/Caddy before building, build the image on a separate machine/CI runner, or temporarily increase capacity within the budget. The update procedure must still back up the database before migrations.

`mem_limit` is supported by plain Docker Compose. Current Docker Compose also maps supported `deploy.resources.limits` into local container constraints; it is not accurate to describe those limits as exclusively Swarm-only. This guide uses the service-level setting for clarity. See [Compose container memory limits](https://docs.docker.com/reference/compose-file/services/) and the [Docker Compose resource implementation](https://github.com/docker/compose/blob/main/pkg/compose/create.go).

Caddy obtains and renews certificates and redirects HTTP to HTTPS when DNS and ports are correct. Persist `/data` so certificate state survives container replacement. See [Caddy HTTPS requirements](https://caddyserver.com/docs/quick-starts/https).

Create one root-owned command wrapper to keep the Compose project name, environment, and file consistent:

```bash
sudo tee /usr/local/bin/es-compose > /dev/null <<'EOF'
#!/bin/bash
set -euo pipefail
cd /opt/expense-splitter
exec /usr/bin/docker compose --project-name expense-splitter-prod \
  --env-file .env.production -f compose.production.yaml "$@"
EOF
sudo chmod 755 /usr/local/bin/es-compose
sudo es-compose config --quiet
```

Expected: validation exits successfully. Use `config --quiet`; ordinary `config` prints resolved secrets. Treat root access, Docker access, and deployment-file write access as privileged access.

## M. Build and start the database

```bash
cd /opt/expense-splitter
sudo es-compose pull db caddy
sudo es-compose build api
sudo es-compose up -d --wait db
sudo es-compose ps
```

The first build may take several minutes. Do not repeatedly restart it because dependency installation appears quiet. If memory is exhausted, inspect system logs and use the optional swap or a larger instance within your budget.

Check the application role without showing a password:

```bash
sudo es-compose exec -T db psql -U postgres -d expense_splitter -c "SELECT rolname, rolsuper FROM pg_roles WHERE rolname = 'expense_app';"
```

Expected: `expense_app` exists and `rolsuper` is false. PostgreSQL data is in the `expense-splitter-prod_postgres_data` Docker volume. Rebuilding the API does not erase it.

## N. Run migrations, then start the API

```bash
sudo es-compose run --rm --no-deps api alembic upgrade head
sudo es-compose run --rm --no-deps api alembic current
sudo es-compose up -d --wait api caddy
sudo es-compose ps
```

Migrations use `DATABASE_URL` from the API environment. The current `alembic.ini` has a placeholder URL, so `alembic/env.py` falls back to application settings. If that configuration changes later, verify the migration target before running it. Do not run migration autogeneration on the deployed server; create and review migrations in development.

Verify HTTPS from a client:

```bash
curl -fsS https://api.example.com/health
curl -fsS https://api.example.com/ready
curl -I http://api.example.com/health
```

Expected: `{"status":"ok"}`, `{"status":"ready"}`, and an HTTP redirect to HTTPS. Open `https://api.example.com/docs` to inspect the API. `/health` is a process check; `/ready` also checks the database.

If you do not have a domain yet, use an SSH tunnel for private testing instead of exposing authentication over public HTTP. Start only `db` and `api`, then from Windows use an SSH tunnel to a temporary loopback-only API port if you deliberately add one. Complete the domain/HTTPS setup before inviting public users; the configuration above does not publish port 8000.

## O. Perform a functional smoke test

In Swagger UI at `/docs`:

1. Register two demo accounts using test email addresses and unique passwords.
2. Authorize with the first account using the OAuth login form; its username is the email.
3. Create a group and confirm the creator has the admin role.
4. Add the second account using exactly one of `user_id` or `email`.
5. Create an equal expense for both users, for example 1000 minor units. Supply a unique `Idempotency-Key` header and the actual returned IDs.
6. Submit the identical request with the same key. Expect HTTP 200 and the same expense ID. Change its amount with the same key and expect 409.
7. Read balances; their net sum should be zero. Check pairwise balances and simplification.
8. Log in as the second user and record a settlement to the first. Confirm balances change in the expected direction.
9. Verify that another unrelated account cannot access that group's data.

Do not run pytest, seed scripts, or Locust against production data. The tests intentionally truncate their configured test database. Existing automated tests should run in CI with a separate `_test` database. Load testing a small burstable EC2 server can exhaust CPU credits or create unnecessary charges.

## P. Install the AWS CLI and create the backup bucket

Install the x86_64 AWS CLI on the Ubuntu host:

```bash
cd /tmp
curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o awscliv2.zip
unzip -q awscliv2.zip
sudo ./aws/install
aws --version
cd /opt/expense-splitter
```

If already installed, follow the official update procedure rather than repeating a conflicting installation. For package signature verification, use [AWS CLI installation instructions](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html).

In the S3 console:

1. Create a globally unique general-purpose bucket in your EC2 region.
2. Leave **Block all public access** enabled and ACLs disabled.
3. Use default SSE-S3 encryption. Keep versioning disabled for this simple timestamped-backup approach, or configure noncurrent-version retention if you enable it.
4. Add a lifecycle rule for the `postgres/` prefix to expire backups after 30 days. Adjust retention if you need a longer recovery window and have budget for it.
5. Do not put passwords, key files, or public data in the bucket policy.

The daily schedule retains 30 independent dumps, not continuous transaction history. Review bucket storage growth as the database grows.

## Q. Give EC2 a limited backup role

In IAM, create a role trusted by the **EC2** service. Add an inline policy with your bucket's actual name substituted:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::YOUR_BACKUP_BUCKET/postgres/*"
    },
    {
      "Effect": "Allow",
      "Action": "s3:ListBucket",
      "Resource": "arn:aws:s3:::YOUR_BACKUP_BUCKET",
      "Condition": {"StringLike": {"s3:prefix": ["postgres", "postgres/*"]}}
    }
  ]
}
```

Attach it to the EC2 instance using Actions > Security > Modify IAM role. Do not attach AdministratorAccess or save static AWS access keys on the server. Host-side CLI commands use temporary instance-role credentials; application containers do not need AWS credentials. Keep IMDSv2 required and hop limit 1.

This policy grants no `s3:DeleteObject`, but it does not make backups immutable: `PutObject` can overwrite an existing known key in an unversioned bucket. Timestamped object names reduce accidental collisions; they do not protect against a compromised writer deliberately overwriting objects. Versioning and appropriately configured S3 Object Lock are separate protections if your recovery requirements call for them; enabling versioning also requires noncurrent-version lifecycle rules to control retained storage costs.

Verify the identity, then list only the backup prefix:

```bash
aws sts get-caller-identity
aws s3 ls s3://YOUR_BACKUP_BUCKET/postgres/ --region YOUR_REGION
```

An empty listing is normal before the first backup. See [S3 policy examples and permissions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/example-bucket-policies.html).

## R. Automate backups

Create a root-readable configuration file. Replace both values:

```bash
sudo tee /etc/expense-splitter-backup > /dev/null <<'EOF'
BACKUP_BUCKET=YOUR_BACKUP_BUCKET
AWS_REGION=ap-south-1
EOF
sudo chmod 600 /etc/expense-splitter-backup
sudo install -d -m 700 /var/backups/expense-splitter
```

Create the backup script:

```bash
sudo tee /usr/local/sbin/expense-splitter-backup > /dev/null <<'EOF'
#!/bin/bash
set -euo pipefail
umask 077
source /etc/expense-splitter-backup
exec 9>/run/lock/expense-splitter-backup.lock
flock -n 9 || exit 0
stamp=$(date -u +%Y%m%dT%H%M%S)-$$
dump_file="/var/backups/expense-splitter/${stamp}.dump"
trap 'rm -f -- "$dump_file"' EXIT
/usr/local/bin/es-compose exec -T db pg_dump \
  -U postgres -d expense_splitter -Fc --no-owner --no-acl > "$dump_file"
test -s "$dump_file"
/usr/local/bin/es-compose exec -T db pg_restore --list < "$dump_file" > /dev/null
# A completed archive must survive upload failures or interruption.
trap - EXIT
if /usr/local/bin/aws s3 cp "$dump_file" \
  "s3://${BACKUP_BUCKET}/postgres/${stamp}.dump" \
  --region "$AWS_REGION" --sse AES256 --only-show-errors; then
  rm -f -- "$dump_file"
  echo "Backup uploaded successfully: ${stamp}.dump"
else
  echo "Upload failed; local dump retained at $dump_file" >&2
  exit 1
fi
EOF
sudo chmod 750 /usr/local/sbin/expense-splitter-backup
sudo /usr/local/sbin/expense-splitter-backup
aws s3 ls s3://YOUR_BACKUP_BUCKET/postgres/ --region YOUR_REGION
```

The script creates a PostgreSQL custom-format archive and uploads it only after successful creation and archive inspection. Its EXIT trap removes partial or rejected dumps before that point. After inspection, automatic exit cleanup is disabled: a failed upload exits nonzero and retains the archive locally for retry or manual recovery. A successful upload is followed by local cleanup. Archive listing is a structural check, not a substitute for the restore exercise in section S. `pg_dump` provides a consistent database snapshot, but does not include cluster roles; preserve the environment file and bootstrap configuration separately. See [PostgreSQL pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html).

If an upload fails, find the retained root-readable file at the path in the error log. Retry uploading that exact file to the intended private backup prefix, check that the upload succeeded, and only then remove its local copy. Retained failed uploads and pre-restore dumps are not automatically expired locally; monitor disk usage and review them explicitly. Do not delete your only verified recovery copy to make space.

Schedule daily backups, with times interpreted in the server's timezone:

```bash
timedatectl
sudo tee /etc/cron.d/expense-splitter-backup > /dev/null <<'EOF'
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
15 2 * * * root /usr/local/sbin/expense-splitter-backup >> /var/log/expense-splitter-backup.log 2>&1
EOF
sudo chmod 644 /etc/cron.d/expense-splitter-backup
sudo systemctl enable --now cron
sudo tee /etc/logrotate.d/expense-splitter-backup > /dev/null <<'EOF'
/var/log/expense-splitter-backup.log {
    weekly
    rotate 4
    compress
    missingok
    notifempty
    create 600 root root
}
EOF
```

Verify the next scheduled upload in S3; installing a cron file is not proof that it ran. Check the log and the age of the latest object daily. Configure a notification or external check if you need unattended backup-failure alerts.

## S. Test restoring a backup

A successful upload is not enough: test recovery before relying on backups. Use a disposable database inside the same PostgreSQL instance for this exercise; it does not replace the live database.

Download one of your own recent dumps to `/tmp/expense-restore.dump`:

```bash
umask 077
aws s3 cp s3://YOUR_BACKUP_BUCKET/postgres/EXACT_BACKUP_FILENAME.dump \
  /tmp/expense-restore.dump --region YOUR_REGION
sudo es-compose exec -T db createdb -U postgres expense_splitter_restore_test
sudo es-compose exec -T db pg_restore -U postgres \
  --dbname=expense_splitter_restore_test --no-owner --no-acl \
  --exit-on-error --single-transaction < /tmp/expense-restore.dump
sudo es-compose exec -T db psql -U postgres -d expense_splitter_restore_test \
  -c "SELECT version_num FROM alembic_version; SELECT count(*) FROM users; SELECT count(*) FROM expenses;"
```

Inspect representative balances and known records. Restoring with `--exit-on-error` must finish successfully; do not ignore restore errors. These commands use the administrator role in the disposable database. Live recovery must also give the application role ownership, as described below. See [PostgreSQL pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html).

After checking the target database name, clean up only the disposable test:

```bash
sudo es-compose exec -T db dropdb -U postgres expense_splitter_restore_test
rm -f /tmp/expense-restore.dump
```

Never substitute `expense_splitter` into that cleanup command during a recovery test.

## T. Monitor, secure, and maintain the service

Routine checks:

```bash
sudo es-compose ps
sudo es-compose logs --tail=100 api caddy
sudo docker stats --no-stream
df -h
free -h
sudo tail -n 20 /var/log/expense-splitter-backup.log
```

Use EC2's standard monitoring for CPU, network, status checks, and CPU credit balance. Disk and memory need host checks or a separately configured monitoring agent; they are not automatically covered by basic EC2 CPU graphs. Use an HTTPS uptime check against `/ready` if you need alerts outside the server. Keep monitoring retention short enough for the budget.

Operational rules:

- Only Caddy publishes application ports. Docker port publishing can interact with host firewalls, so use the EC2 security group and inspect published ports instead of relying only on UFW.
- Never print resolved Compose configuration, JWTs, passwords, authorization headers, or full request bodies into troubleshooting tickets.
- Keep the login key and `.env.production` private. The API and database are not a replacement for host access controls.
- Apply Ubuntu and Docker updates in a maintenance window. Reboot when required and confirm all services recover afterward.
- Docker log rotation is configured above; still inspect disk usage because images, volumes, and other logs also consume space.
- A failed health check does not itself trigger a Docker restart. Investigate persistent failures and configure external alerting if needed.
- Public registration currently has no dedicated abuse/rate-limit layer. Before inviting unknown users or storing sensitive real data, add and test request limits and an appropriate authentication/privacy policy.
- The API's docs are public in the current application. Decide whether that is suitable for your use case.

For a browser-based frontend hosted at another origin, configure explicit CORS origins in application code. The current backend does not contain that frontend integration. Swagger on the API hostname works without cross-origin setup.

## U. Deploy application updates

Updates in this simple setup have a maintenance window. Do not use a blind `git pull` followed by a restart while writes continue through a schema migration.

Before each update: run CI, review migrations, confirm disk space, confirm the latest backup, and choose an exact tested Git commit. Production templates should be committed or saved separately before you depend on them. Do not commit the secret environment file.

Record the old source revision and image:

```bash
cd /opt/expense-splitter
sudo install -d -m 700 /var/lib/expense-splitter
git rev-parse HEAD | sudo tee /var/lib/expense-splitter/last-good-commit > /dev/null
sudo docker image tag expense-splitter:current expense-splitter:rollback
git fetch origin
git checkout --detach YOUR_TESTED_NEW_COMMIT_SHA
sudo es-compose build api
```

If the build fails, the running deployment is unchanged. After a successful build, pause public traffic and writes, then capture the final pre-migration backup:

```bash
sudo es-compose stop caddy api
sudo /usr/local/sbin/expense-splitter-backup
sudo es-compose run --rm --no-deps api alembic upgrade head
sudo es-compose up -d --wait api caddy
curl -fsS https://api.example.com/ready
```

Run commands one at a time. Stop the procedure if backup or migration fails; do not proceed automatically to startup. When production configuration also changes, review it separately and keep a copy of its previous version. Recheck smoke tests after the update. A schema change that takes a long lock should be tested with representative data before deployment.

## V. Roll back or recover after a failure

### Application-only rollback

If the new schema is backward-compatible with the previous image, restore the saved image tag and source revision:

```bash
cd /opt/expense-splitter
sudo es-compose stop caddy api
git checkout --detach "$(sudo cat /var/lib/expense-splitter/last-good-commit)"
sudo docker image tag expense-splitter:rollback expense-splitter:current
sudo es-compose up -d --no-build --wait api caddy
curl -fsS https://api.example.com/ready
```

This does not undo database migrations. Do not run `alembic downgrade` automatically: review whether it discards data or conflicts with bootstrap-owned extensions. A source rollback also does not restore untracked deployment files; restore their saved versions if needed.

### Restore the live database

Only do this during a deliberate recovery window. It replaces the live database and loses writes made after the chosen dump. First download and test your trusted backup using section S, then download it again to `/tmp/expense-restore.dump` if you removed that file during test cleanup. Preserve the current source revision, image, and configuration too.

After verifying that the destination is this deployment and that the backup file is correct, run the following block as a unit. It checks the chosen archive, stops the writers, and creates a separate pre-restore dump of the current database. Every step must succeed before `dropdb` can run. The pre-restore dump is retained under `/var/backups/expense-splitter/`, independent of the dump being restored.

```bash
sudo bash <<'RESTORE'
set -euo pipefail
umask 077
restore_file=/tmp/expense-restore.dump
test -s "$restore_file"
/usr/local/bin/es-compose exec -T db pg_restore --list < "$restore_file" > /dev/null
/usr/local/bin/es-compose stop caddy api
install -d -m 700 /var/backups/expense-splitter
pre_restore_dump="/var/backups/expense-splitter/pre-restore-$(date -u +%Y%m%dT%H%M%S)-$$.dump"
/usr/local/bin/es-compose exec -T db pg_dump \
  -U postgres -d expense_splitter -Fc --no-owner --no-acl > "$pre_restore_dump"
test -s "$pre_restore_dump"
/usr/local/bin/es-compose exec -T db pg_restore --list < "$pre_restore_dump" > /dev/null
echo "Pre-restore archive retained at $pre_restore_dump"
/usr/local/bin/es-compose exec -T db dropdb -U postgres --force expense_splitter
/usr/local/bin/es-compose exec -T db createdb -U postgres -O expense_app expense_splitter
/usr/local/bin/es-compose exec -T db psql -U postgres -d expense_splitter \
  -v ON_ERROR_STOP=1 -c 'CREATE EXTENSION IF NOT EXISTS citext;'
/usr/local/bin/es-compose exec -T db pg_restore -U postgres --role=expense_app \
  --dbname=expense_splitter --no-owner --no-acl \
  --no-comments --exit-on-error --single-transaction < "$restore_file"
RESTORE
```

If the pre-restore dump or archive inspection fails, the block exits before deleting the live database and leaves the services stopped. Investigate and decide whether to restart the existing deployment. If the current database is genuinely too damaged to dump, use a separately reviewed disaster-recovery procedure rather than deleting these checks casually. A successful local pre-restore dump protects against this database replacement, not loss of the whole server; copy it off-host when possible and retain it until recovery is verified.

The live restore skips comments because `citext` is bootstrap-owned by `postgres`; the application role must not attempt to replace its administrator-owned extension comment. Other restored objects are created as `expense_app`. Select the application image/source revision matching that backup's schema. If the selected application needs newer migrations, run them deliberately before startup. Then start the API and Caddy, verify `/ready`, and inspect actual records and balances. Preserve recovery logs and investigate the cause.

### Entire instance lost

Launch a replacement server and repeat this guide using the saved source revision, deployment files, and environment secrets. Let bootstrap create the roles on its new empty volume, restore a trusted dump, and re-associate the Elastic IP. Restore Caddy's saved data if available or let it issue fresh certificates; frequent issuance can encounter CA rate limits. The database dump plus recoverable secrets/configuration is the minimum recovery set.

## W. Troubleshoot common problems

| Symptom | Check and fix |
|---|---|
| SSH timeout | Instance running, Internet Gateway route, Elastic IP association, and TCP 22 allowed from your current IP. |
| SSH permission denied | Correct `ubuntu` username, matching key pair, and restricted local key permissions. |
| Certificate issuance fails | DNS A record, stale AAAA record, ports 80/443, conflicting listener, Caddy logs, and DNS-provider proxy settings. |
| HTTPS returns 502 | API state, `sudo es-compose logs --tail=100 api`, and database health. |
| `/health` works but `/ready` fails | Application database credentials, role existence, database state, and network connectivity. |
| `relation ... does not exist` | Migrations were not applied to the API's actual database. Check `alembic current`. |
| `citext` missing | Initial database setup or the first migration did not complete; inspect migration errors as the proper owner/admin. |
| Password authentication fails after editing env | Existing database passwords do not change when POSTGRES_PASSWORD or APP_DB_PASSWORD environment values change. Rotate the actual roles deliberately, then update configuration. |
| Init script did not run | Initialization only runs on an empty data volume. Inspect the existing database; do not delete its volume to rerun initialization. |
| API exits because JWT configuration is invalid | Strong JWT secret and `ENVIRONMENT=production` must reach the API container. |
| Build fails during `uv sync --locked` | Lock file, Python compatibility, network access, disk space, and RAM. Update dependencies in development, not by removing `--locked` in production. |
| Register/login requests become slow | Argon2 password hashing is expensive; inspect memory, CPU credits, and traffic. Do not reduce password security simply to hide server saturation. |
| 422 when adding members | Supply exactly one of user_id or email. |
| 422 when creating/editing an expense | Equal split spec is a list; other split specs are objects. Check the response validation detail. |
| 409 on repeated requests | An Idempotency-Key was reused with a changed payload, or an expense was already reversed. |
| Backup AccessDenied | Instance-role attachment, bucket name/region, object prefix, and IAM/bucket policy. |
| Backup cron has no output | Check `systemctl status cron`, file permissions, server timezone, and the backup log. |
| Containers do not recover after reboot | Docker enabled, restart policies, persisted files/volumes, and service logs. |
| Disk nearly full | Inspect image usage, logs, and volume growth. Back up before cleanup; never blindly prune volumes. |

Useful diagnostics:

```bash
sudo es-compose ps
sudo es-compose logs --tail=100 db api caddy
sudo es-compose run --rm --no-deps api alembic current
sudo docker system df
sudo journalctl -u docker --since '30 minutes ago' --no-pager
dig +short api.example.com A
```

## X. Cost control after launch

Check costs the day after deployment and weekly thereafter. Confirm that the actual region, instance size, and running resources match the budget. Watch CPU credits during testing.

Stopping EC2 stops its compute usage, but retained EBS volumes, allocated IPv4 addresses, snapshots, and stored backups can still cost money. A retained Elastic IP remains chargeable. Stopping containers alone does not stop EC2 billing. Keep a calendar reminder before your account-plan deadline.

Avoid growing an image archive indefinitely. Preserve the current and rollback images; remove only specific older images after identifying them. Never use `docker compose down -v` or `docker system prune --volumes` as routine maintenance: they can remove database data.

If continued hosting no longer serves your goal, export your backup and tear the resources down instead of consuming credits passively.

## Y. Final launch checklist

- [ ] The correct AWS account, region, credit balance, and expiration are recorded.
- [ ] MFA and budget alerts are configured and verified.
- [ ] Only one intended EC2 server and one intended public IP are allocated.
- [ ] SSH is limited to your IP; database and API ports are not public.
- [ ] The domain resolves to the intended Elastic IP and HTTPS works without certificate warnings.
- [ ] Production secrets are generated, excluded from Git/build context, and saved securely for recovery.
- [ ] The API connects with the non-superuser application database role.
- [ ] Migrations are current; `/health` and `/ready` pass.
- [ ] Registration, login, authorization, expenses, settlements, balances, and replay/conflict behavior were checked.
- [ ] A backup reached private S3, and a restore into a disposable database succeeded.
- [ ] The backup schedule ran successfully at least once; failure monitoring has an owner.
- [ ] Disk/log retention, OS patching, and cost reviews have a schedule.
- [ ] The deployed commit and rollback image are recorded.
- [ ] No test runner or load test is pointed at the live database.

## Z. Tear down cleanly and retain recovery data

When you are finished hosting:

1. Stop new traffic, take a final dump, and download a verified copy to secure storage outside AWS. Save the environment secrets, exact source revision, and deployment templates privately. Do not rely on an account that is about to close as the only place your backup exists.
2. In the correct region and account, terminate the intended EC2 instance. Confirm whether its root volume is set to delete on termination. Docker volumes on that disk disappear with it.
3. Inspect EBS for detached volumes and snapshots associated with this project. Delete only those you deliberately no longer need after verifying your backup.
4. Disassociate and release the project's Elastic IP. Termination alone does not necessarily release an allocated Elastic IP.
5. Remove or update the API DNS record so it does not point to an address you no longer control.
6. If no longer needed, delete the backup objects and bucket only after confirming the external recovery copy. Versioned buckets require deleting versions and delete markers too.
7. Remove project-specific IAM roles/policies and security groups once nothing uses them. Retain your account security settings and budget alerts until you confirm no resources remain.
8. Review all regions where you experimented, then check Billing again after usage data updates. Do not assume an empty EC2 screen means every billable resource is gone.

## What was verified when writing this guide

The repository's Dockerfile, development Compose configuration, application settings, health/readiness endpoints, dependency configuration, CI workflow, and Alembic URL selection were inspected. The first migration requires `citext`. Current official AWS, Docker, Caddy, and PostgreSQL documentation is linked beside the relevant instructions.

The included Bash command blocks and embedded shell scripts passed local syntax checks, the IAM policy parsed as JSON, and Docker Compose accepted the extracted production configuration with placeholder secrets. These checks do not launch containers or prove a working deployment.

After the backup/recovery review, isolated command-stub checks covered successful backups, failed uploads, failed dumps, and failed archive inspection. They confirmed that upload failures retain completed archives, earlier failures remove partial/rejected dumps, and successful uploads clean up locally. Separate restore checks confirmed that an invalid source archive, failed pre-restore dump, or failed pre-restore archive inspection prevents the destructive database-drop step. Compose configuration checks confirmed all three memory limits. These were local failure-path checks, not real S3 uploads, PostgreSQL restores, or runtime memory-load tests.

The deployment templates and commands in this guide are instructions for a new deployment; they have not been executed against your AWS account. Region availability, costs, domain ownership, credentials, DNS propagation, certificate issuance, and recovery time must be verified during your actual deployment. A successful local application test run does not prove that AWS networking or backups have been configured.

## GitHub Actions status

The existing [CI workflow](../.github/workflows/ci.yml) runs on pushes and pull requests to `main`. It installs locked dependencies, checks linting and formatting, runs migrations against a disposable database, and runs pytest.

**Automatic deployment to EC2 is not configured yet.** Until a deployment workflow is added, use the manual procedure above. The planned deployment workflow will deploy the exact commit after successful CI, serialize production deployments, and perform the backup, migration, restart, and readiness checks on EC2. Production secrets will remain on the server.
