# Campus Aei

**Good food, carried forward.**

Campus Aei is a campus food-sharing prototype built with Python and PostgreSQL. It connects campus outlets and one-off events with people who can collect surplus food, supporting both free and discounted offers in one workflow.

Students browse food, reserve portions and track their pickups. Provider members publish offers, confirm collections and record where remaining food goes. PostgreSQL enforces the eligibility, quantity, payment and state-transition rules behind both the web app and the command-line interface.

![Campus Aei student homepage with synthetic demo offers](docs/images/student-home.jpg)

## Features

- **Find food:** search and filter offers by source, price type and Sydney pickup date. Review the collection window, directions, handling notes and exact total before reserving.
- **Places and events:** browse registered outlets and event sources, including sources without currently available food.
- **Shared daily allowance:** each eligible user can allocate two portions per Sydney pickup-start date, across all providers and both pricing types.
- **Reservation history:** see pickup numbers and collection details, cancel before the deadline, and retain collected, cancelled and missed bookings.
- **Provider workspace:** manage only the sources, batches and collections belonging to providers where the current account is an active member.
- **Atomic collection:** record a pickup, the exact payment when required, and the collected status in one database transaction.
- **Food destination records:** account for remaining portions as donated elsewhere, composted, disposed of or unknown, without exceeding the batch's remaining balance.
- **Web and CLI:** two interfaces use the same restricted PostgreSQL functions.

All bundled users, venues, food and payments are synthetic. This is an academic prototype, not an official university service. The local **Demo controls** selector demonstrates different database identities. It is not production authentication or university single sign-on, and the app does not process online payments.

## Technology and architecture

| Layer | Implementation |
|---|---|
| Interface | HTML, CSS and JavaScript modules |
| Local web server | Python standard-library HTTP server |
| Database client | Psycopg 3, with parameter binding and `Decimal` values |
| Database | PostgreSQL, declarative constraints and PL/pgSQL functions |
| UI checks | Node.js and jsdom, used only during development |
| Visual assets | Locally bundled WebP illustrations and selected Tabler SVG icons |

```mermaid
flowchart TD
    browser["Browser interface<br/>frontend/"]
    server["HTTP server and API<br/>backend/web_app.py"]
    cli["Command-line interface<br/>python -m backend.app"]
    shared["Shared database operations<br/>backend/app.py"]
    db[("PostgreSQL<br/>Functions, constraints and tables<br/>database/01_schema.sql")]

    browser -->|HTTP requests| server
    server --> shared
    cli --> shared
    shared -->|Psycopg: bound parameters and transactions| db
```

The web server and CLI both use the database operations in `backend/app.py`. The CLI entry point is part of that same module. PostgreSQL enforces the business rules through the shared database API.

The frontend contains static browser files. The backend serves them and handles API requests, while `database/` contains the PostgreSQL implementation. One Python process serves both the interface and API, so there is no separate frontend server or build step. Run the commands below from the repository root.

Each application operation runs as a mapped PostgreSQL login. Identity comes from `session_user`, rather than a user ID supplied by the browser. Runtime logins execute the approved functions without direct table-write privileges. Write operations use `READ COMMITTED` transactions and row locks where stock, allowance or outcome totals must remain consistent.

## Requirements

- **Python 3.10+**, tested with Python 3.12.
- **PostgreSQL 18**, tested with PostgreSQL 18.4. Install and start the database server separately.
- A local administrative PostgreSQL account for initial setup. It must be able to create databases and roles and manage the shared application role. Application runtime profiles receive neither database-creation nor role-creation privileges.
- **Node.js 24.13+** only if you want to run the optional frontend tests. Node is not required to run the app.

## Installation

### 1. Clone the repository

```sh
git clone https://github.com/chenne0819/campus-aei.git
cd campus-aei
```

Run the following commands from the repository root.

If the repository is private, the owner must grant your GitHub account access before you can clone it. A repository link alone does not grant access.

### 2. Create a Python environment

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 3. Configure the setup connection

Point the standard PostgreSQL environment variables at your local server. Replace the username and port if your installation uses different values.

**Windows PowerShell**

```powershell
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '5432'
$env:PGUSER = 'postgres'
$env:PGDATABASE = 'postgres'
```

**macOS / Linux**

```sh
export PGHOST=127.0.0.1
export PGPORT=5432
export PGUSER=postgres
export PGDATABASE=postgres
```

If the server requires a password, configure your local libpq password file: `%APPDATA%\postgresql\pgpass.conf` on Windows or `~/.pgpass` on macOS/Linux. Entries use `host:port:database:username:password`. Setup and integration tests connect to newly generated database names, so the local administrative entry should cover those names, for example `127.0.0.1:5432:*:postgres:YOUR_LOCAL_PASSWORD`. On macOS/Linux, restrict the file to your account with `chmod 600 ~/.pgpass`. Keep real credentials out of source files and Git commits.

### 4. Create a fresh demo database

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m backend.setup_demo --config demo_config.json
```

**macOS / Linux**

```sh
.venv/bin/python -m backend.setup_demo --config demo_config.json
```

Setup creates a uniquely named database, installs `database/01_schema.sql`, loads `database/02_demo_data.sql`, and creates separate restricted logins with random passwords. Their connection details are stored in the private, Git-ignored `demo_config.json` file. Protect this file with your account's filesystem permissions.

The installer refuses to overwrite a configuration or reuse an existing database. For another demonstration, use a new filename such as `demo_config_second.json`. Initial open offers expire about three hours after setup, so create a fresh demo before a later presentation. Existing databases are not reset or removed.

## Run the web app

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe -m backend.web_app --config demo_config.json --port 8765
```

**macOS / Linux**

```sh
.venv/bin/python -m backend.web_app --config demo_config.json --port 8765
```

Open **http://127.0.0.1:8765/**. Use this exact host rather than `localhost`, because request checks match the server's configured address. Choose another port with `--port` if necessary. Press `Ctrl+C` in the terminal to stop the server.

The server binds only to loopback. It is intended for local demonstrations, not public hosting.

### Demo profiles

Open **Demo controls** in the page header to switch accounts.

| Profile | Purpose |
|---|---|
| Student · Alex | Eligible student for reservations and collection history |
| Student · Sam | A second eligible student with independent history |
| Provider · Campus café | Member of the café provider, with two outlet sources |
| Provider · Student society | Member of the society provider, with an event source |
| Provider · University unit | Member of the unit provider, with historical outcome records |
| Suspended account (test) | Demonstrates rejected account access |

Provider members may also be eligible claimants. `MANAGER` and `STAFF` are recorded membership labels with equal workflow permissions within their provider. Neither is a database-administrator role.

### Try the main workflow

1. As Alex, reserve one **Demo discounted lunch** and one **Demo free workshop meals** portion. The shared daily allowance becomes zero.
2. Cancel the workshop booking before its cutoff. One portion becomes available again, while the cancelled booking remains in the history.
3. Switch to the café member and open **Collections**. Try confirming the lunch with `4.49` instead of `4.50`. The database rejects it without saving a pickup or payment.
4. Confirm with the correct `4.50` and a payment method. Pickup, payment and collected status are saved together.
5. Switch to the society member and close the seeded expired batch. Its pending booking becomes `NO_SHOW`.
6. Switch to the university-unit member and open **Food outcomes**. Record the three unaccounted portions as donated elsewhere to resolve the outstanding balance.

The provider workspace also supports publishing new offers and withdrawing open batches before pickup ends. Use the actual IDs returned by the application if you perform these operations through the CLI.

## Run the CLI

The CLI uses the same config and database functions. On Windows:

```powershell
.\.venv\Scripts\python.exe -m backend.app --config demo_config.json --profile claimant menu
.\.venv\Scripts\python.exe -m backend.app --config demo_config.json --profile claimant browse
.\.venv\Scripts\python.exe -m backend.app --config demo_config.json --profile claimant reserve 1 1
.\.venv\Scripts\python.exe -m backend.app --config demo_config.json --profile claimant mine
```

On macOS/Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. In the interactive menu, use `quit` to leave. Run `.\.venv\Scripts\python.exe -m backend.app --help` or `.\.venv\Scripts\python.exe -m backend.app publish --help` on Windows for available arguments. Use the corresponding virtual-environment interpreter on macOS/Linux. Global options `--json` and `--compact` provide machine-readable output or shorter tables.

The public operations are `browse`, `context`, `allowance`, `mine`, `publish`, `reserve`, `cancel`, `collect`, `close`, `withdraw`, `dispose` and `outcomes`.

## Database design

The model has **10 tables and 13 foreign keys**. A provider owns food sources. Each batch references one source and one pickup location. Reservations connect users to batches, and collection, payment and destination records preserve the resulting history.

| Table | Responsibility | Keys and relationships |
|---|---|---|
| `user_account` | Identity, account status and claiming eligibility | PK `user_id`; unique email and optional login mapping |
| `provider` | Food business, student organisation or university unit | PK `provider_id` |
| `provider_membership` | Users authorised to work for a provider | Composite PK `(provider_id, user_id)`; both are foreign keys |
| `pickup_location` | Building, collection point and directions | PK `location_id` |
| `food_source` | Outlet or one-off event belonging to a provider | PK `source_id`; FK `provider_id`; event dates required only for events |
| `food_batch` | Food quantity, pricing, pickup window and lifecycle | PK `batch_id`; FKs `source_id`, `location_id` |
| `reservation` | A user's quantity and status for a batch | PK `reservation_id`; FKs `user_id`, `batch_id`; unique `(user_id, batch_id)` |
| `pickup_record` | Who confirmed a collection and when | PK/FK `reservation_id`; FK `confirmed_by` to the member account |
| `payment_record` | Exact amount and method for a paid collection | PK `payment_id`; unique FK `reservation_id`; FK `recorded_by` |
| `batch_disposition` | Additional portions assigned a final destination | PK `disposition_id`; FKs `batch_id`, `recorded_by` |

### Entity–relationship model

The project's original ER model is presented in three views of the same database.

**Supply and provider membership**

![Original ER model: providers, membership, food sources, batches and pickup locations](docs/database/ER_A_Supply.svg)

**Reservations and collection**

![Original ER model: reservations, users and pickup records](docs/database/ER_B_Reservations.svg)

**Payments and food outcomes**

![Original ER model: payments and batch dispositions](docs/database/ER_C_Outcomes.svg)

Download the editable [ER model](docs/database/Campus_Surplus_ERD.drawio) or [relational model](docs/database/Relational_Model.drawio). The relational model is also available as rendered [page 1](docs/database/RM_1.svg) and [page 2](docs/database/RM_2.svg). The executable definition is [database/01_schema.sql](database/01_schema.sql).

### Integrity and transaction rules

- An event has a valid start/end interval. Its event schedule is distinct from a batch's pickup window.
- Batch timing satisfies `published_at <= pickup_start < pickup_end <= safe_until`. The cutoff is `pickup_end`.
- Portions are positive integers. Money uses exact decimal values. Offers are free or have a positive price below the reference price.
- Published batch details cannot be edited through the runtime API.
- A user has at most one reservation per batch, including cancelled reservations. `CONFIRMED`, `COLLECTED` and `NO_SHOW` quantities count toward the shared daily allowance. `CANCELLED` quantities do not.
- A timely cancellation releases the reserved quantity and allowance without deleting history.
- Collection is for the full reservation during its pickup window. Paid collection requires the exact amount and `CASH` or `CARD`. Free collection creates no payment record.
- Batch transitions are `OPEN → WITHDRAWN` before the cutoff or `OPEN → CLOSED` at/after it. Both destination states are final. Closing marks pending reservations `NO_SHOW`.
- Destination records require a terminal batch with no pending reservations. Collected quantities plus recorded destinations cannot exceed supply. A recorded `UNKNOWN` destination is distinct from an unaccounted balance.

These guarantees apply to restricted runtime accounts using the public API. Database owners remain trusted administrators. Cross-table workflow consistency is not claimed to be enforced against arbitrary owner-level updates.

### Database API

| Application operation | PostgreSQL function |
|---|---|
| Browse available food | `csf_available_batches()` |
| Load account capabilities and scoped workspace | `csf_context()` |
| Check a pickup-date allowance | `csf_daily_allowance()` |
| Read own reservation history | `csf_my_reservations()` |
| Publish an offer | `csf_publish_batch()` |
| Reserve portions | `csf_reserve()` |
| Cancel a booking | `csf_cancel()` |
| Confirm collection and payment | `csf_collect()` |
| Close an expired batch | `csf_close_batch()` |
| Withdraw an open batch | `csf_withdraw()` |
| Add a food destination record | `csf_dispose()` |
| Read outstanding food balances | `csf_outcome_report()` |

The remaining functions are internal helpers for identity, membership, eligibility, quantity validation, locking and allowance calculation. `SECURITY DEFINER` functions use a fixed search path, and runtime roles cannot call the private helpers directly.

## Tests

Use a **local disposable PostgreSQL instance** and the administrative `PG*` settings above. Database test suites create uniquely named databases and logins, then remove their own objects. They do not target the interactive demo database. The shared restricted `campus_surplus_user` group may remain.

**Windows PowerShell**

```powershell
# Set this if PostgreSQL's command-line tools are not on PATH.
$env:PG_BIN = 'C:\Program Files\PostgreSQL\18\bin'

.\.venv\Scripts\python.exe tests/run_workflow_checks.py
.\.venv\Scripts\python.exe tests/run_cli_checks.py
.\.venv\Scripts\python.exe tests/run_web_checks.py
.\.venv\Scripts\python.exe tests/run_security_checks.py
```

On macOS/Linux, use `.venv/bin/python` and place `psql` on `PATH`, or set `PG_BIN` to its directory.

| Suite | Scope |
|---|---|
| Workflow checks | Constraints, provider permissions, quota/stock races, terminal states, exact payment and late-failure rollback |
| CLI checks | Fresh installation, real driver bindings and command-line operations |
| Web checks | Actual HTTP requests against PostgreSQL, account scope and complete workflows |
| HTTP security checks | Host, Origin and token checks, request framing, size limits and malformed input |
| UI state checks | DOM and account-switch behaviour using mocked API responses |

For the optional UI suite:

```sh
npm ci
npm run test:ui
```

Generated `tests/*_Results.json` files are local evidence and are ignored by Git. DOM tests complement the real HTTP/database suites and are not end-to-end browser tests.

## Repository layout

```text
campus-aei/
├── README.md
├── backend/
│   ├── __init__.py
│   ├── app.py             # Shared database operations and CLI
│   ├── web_app.py         # Loopback HTTP server and API handlers
│   └── setup_demo.py      # Fresh database and private connection config
├── frontend/
│   ├── index.html
│   ├── style.css
│   ├── ui.js              # Page state, forms and HTTP calls
│   ├── format.js
│   ├── presentation.js
│   └── assets/            # Local illustrations, icons and license notices
├── database/
│   ├── 01_schema.sql      # Tables, constraints, permissions and SQL functions
│   └── 02_demo_data.sql   # Synthetic interactive demo data
├── tests/                 # Executable checks and synthetic fixtures
├── requirements.txt       # Python dependencies
├── package.json           # Optional frontend test dependencies
└── docs/
    ├── database/          # Editable and rendered project models
    └── images/            # Application screenshot
```

## Scope and security

The prototype uses parameterised application queries, restricted database logins, server-side permission checks, a static-file allowlist, same-origin request checks, a per-server token and request-size limits. Account switching clears previous private UI state.

The demo profile selector intentionally allows a local visitor to choose a synthetic account. It does not establish the visitor's real identity. The Python HTTP server, demo authentication model and configuration-file handling are intended for local use. Public deployment would require a proper authentication/session layer, a production server, managed secrets and deployment-specific review.

Online checkout, refunds, delivery, partial collection and runtime account/catalogue administration are outside the current implementation. Food handling notes and safety deadlines are supplied by providers. The application does not certify food safety or verify that a recorded donation physically occurred.

## Assets and acknowledgements

Decorative food illustrations were generated for this project. They are not photographs of actual listed meals, providers or university venues. Their prompts and delivered-file hashes are recorded in [asset provenance](frontend/assets/provenance.json).

Selected icons come from [Tabler Icons](https://github.com/tabler/tabler-icons), distributed under the MIT license. The [license notice](frontend/assets/TABLER-LICENSE.txt) and [icon provenance](frontend/assets/icons-provenance.json) are included. No external asset CDN is required at runtime.

