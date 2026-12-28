# Task 05: Terraform and Ansible Infrastructure

Provision a 3-VPC, 3-tier network with Terraform, configure servers with Ansible, and restrict internal access to a VPN.

## Requirements

- [x] Provision three VPCs with Terraform (Public, Apps, DBs)
- [x] Design the subnetting and CIDR plan
- [x] Configure routing and connectivity between VPCs
- [x] Implement the 3-tier architecture
- [x] Restrict traffic between tiers
- [x] Provide VPN access to internal servers
- [x] Configure servers with Ansible

## Implementation

Visitors reach only Nginx, which passes each request to the app. Only the app can reach the database. Administrators reach the servers only through the VPN.

```mermaid
flowchart LR
    visitor([Visitor]) -->|HTTP 80| web
    admin([Administrator]) -->|WireGuard, UDP 51820| vpn
    subgraph public[Public VPC, 10.10.0.0/16]
        web[web<br>Nginx reverse proxy]
        vpn[vpn<br>WireGuard server]
    end
    subgraph apps[Apps VPC, 10.20.0.0/16]
        app[app<br>Python service]
    end
    subgraph dbs[DBs VPC, 10.30.0.0/16]
        db[(db<br>PostgreSQL)]
    end
    web -->|8080| app
    app -->|5432| db
    vpn -.->|SSH| web & app & db
```

Terraform creates everything in AWS. Ansible, working through the VPN, sets up what runs inside the servers.

| Path | Contents |
|---|---|
| `terraform/network.tf` | VPCs, subnets, peering connections and routes |
| `terraform/security.tf` | Which connections are allowed |
| `terraform/servers.tf`, `terraform/vpn.tf` | The four servers, and the VPN settings |
| `ansible/site.yml` | The setup of every server |
| `ansible/app.py` | The app: saves each visit in the database, reads the latest ones back and shows the page |
| `workstation/` | A container with the VPN client and Ansible, so the computer needs neither |
| `tests/` | Tests against the running servers |

### Network plan

| VPC | Subnets | Zones | Internet |
|---|---|---|---|
| Public, `10.10.0.0/16` | web `10.10.1.0/24` and `10.10.2.0/24`, vpn `10.10.10.0/24` | a, b | Yes |
| Apps, `10.20.0.0/16` | app `10.20.1.0/24` and `10.20.2.0/24` | a, b | None |
| DBs, `10.30.0.0/16` | db `10.30.1.0/24` and `10.30.2.0/24` | a, b | None |

The ranges do not overlap, because connected VPCs must have different addresses. The second number shows the VPC and the third shows the tier and zone, with space for more. The subnets in zone b are ready for a second server in each tier.

Each tier has its own route table. There is no route from web to the database network. The VPCs are joined by three peering connections, which have no hourly price. A Transit Gateway would cost $0.06 per hour for each VPC and is worth it with many networks, not with three.

### Traffic between tiers

| From | To | Port | Purpose |
|---|---|---|---|
| Internet | web | 80 | Website |
| Internet | vpn | 51820 UDP | VPN |
| web | app | 8080 | Requests |
| app | db | 5432 | Data |
| vpn | web, app, db | 22 | Administration |

Everything else is blocked in both directions, apart from HTTPS for downloading packages. The rules name the tier instead of an address, so a new server in a tier needs no new rule.

The database is protected three times: by routing, by the firewall, and by PostgreSQL itself, which accepts only the app server with a password.

### Servers without internet access

The app and database servers have no route to the internet. Amazon Linux keeps its packages in S3, so they are installed through a private S3 endpoint. It is free and replaces a NAT gateway.

### VPN

WireGuard runs on a small server and answers only to a known key. It costs about $0.015 per hour. AWS Client VPN would cost about $0.15 per hour with one person connected.

VPC peering forwards only traffic that starts inside a connected VPC. The VPN server therefore replaces the address of the client with its own (masquerading).

### Ansible

- **All servers:** name, and SSH with a key only.
- **db:** PostgreSQL 17, with one user and one database for the app.
- **app:** the Python service, running as a temporary user without rights to change the system.
- **web:** Nginx as a reverse proxy.

The playbook ends by sending a request through all three tiers. It uses only modules that come with Ansible, and running it again changes nothing.

### Secrets

The SSH key, VPN keys and database password are generated into `secrets/`, which Git ignores. None of the private keys or the password is stored in the Terraform state. The VPN server reads its own key from AWS Parameter Store, encrypted, and has no other rights in AWS.

### Deploy and remove

Requires Terraform 1.11 or later, Docker, Python 3.9 or later, the AWS CLI and a signed-in profile named `thmanyah`. The servers cost about $0.05 per hour in total.

```bash
mkdir secrets
ssh-keygen -t ed25519 -C ansible -f secrets/ansible        # leave the passphrase empty

cd workstation
docker compose up -d --build                               # creates the VPN keys

terraform -chdir=../terraform init
terraform -chdir=../terraform apply                        # then wait about 3 minutes

docker compose up -d --force-recreate                      # connects the VPN
docker compose exec workstation wg show                    # must show "latest handshake"
docker compose exec workstation ansible-playbook -i inventory.yml site.yml

python ../tests/run_tests.py
```

The address of the website is shown by `terraform -chdir=../terraform output servers`. To open a server:

```bash
docker compose exec workstation ssh 10.30.1.10
```

To remove everything:

```bash
docker compose down
terraform -chdir=../terraform destroy
```

## Validation

All eight tests passed on 27 December 2026 against the real servers.

| Test | Proves |
|---|---|
| `website` | A visit goes through all three tiers, is written to the database and is read back |
| `private` | The app and database servers have no public address. From outside, only the website answers and SSH is closed. |
| `vpn` | SSH reaches all four servers through the VPN. Without it, the database server does not answer. |
| `tiers` | Web reaches app and app reaches the database. Seven other paths between the tiers, and the internet from app and db, are blocked. |
| `secrets` | The database refuses a wrong password, and no key or password is in Git or in the Terraform state |
| `repeat` | Running Ansible and Terraform again changes nothing |
| `failure` | With the database stopped, visitors get a clear message. A killed app returns by itself. |
| `restart` | After all four servers restart, the VPN and the website return by themselves with the data |

### Evidence

| Image | Shows |
|---|---|
| [Website](../report/screenshots/05-website.png) | The page, with the addresses of the three servers and the visits read from the database |
| [Network](../report/screenshots/05-network.png) | Subnets and routes, read from AWS |
| [VPN and Ansible](../report/screenshots/05-vpn-ansible.png) | The VPN connection, SSH to each server, and a second Ansible run with no changes |
| [Test results](../report/screenshots/05-tests.png) | Output of the full test run, rendered as an image |

Limits: each tier has one server, so the failure of a server or its zone stops the site. A production setup would add a load balancer, a second server in zone b and a managed database with a standby copy. The website uses HTTP, because a certificate needs a domain name. The Terraform state is a local file, which suits one person. A team would keep it in S3 with locking.
