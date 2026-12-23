<div align="center">

# 📡 Zabbix Ansible Automation

**Consolidated Ansible automation for Zabbix agent deployment — firewall-aware, and built to replace hours of manual onboarding with minutes.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)
[![Ansible](https://img.shields.io/badge/Ansible-EE0000?style=for-the-badge&logo=ansible&logoColor=white)](https://www.ansible.com/)
[![Zabbix](https://img.shields.io/badge/Zabbix-CC2936?style=for-the-badge&logo=zabbix&logoColor=white)](https://www.zabbix.com/)

[Features](#-features) • [Usage](#-usage) • [How It Works](#-how-it-works)

</div>

---

## ⚠️ The Problem

| Challenge | Impact |
|-----------|--------|
| 🕐 **Manual onboarding** | 1–2 hours per server, every time |
| 🧩 **Fragmented scripts** | Legacy automation scattered across 3 directories with duplicate YAML |
| ☁️ **Poor cloud support** | Non-standard SSH users and key auth broke the old playbooks |
| 🔥 **No firewall awareness** | Operators had to know each customer's firewall setup by hand |

## ✨ The Solution

```
one-command onboarding
        │
        ▼
check the OS ──▶ install + configure Zabbix agent
        │
        ▼
detect firewall (firewalld or UFW) ──▶ open the agent port to Zabbix only
        │
        ▼
register host + assign templates
```

## 🚀 Features

- ✅ **Current OSes** — RHEL, Rocky and AlmaLinux 8–10, Debian 12–13, Ubuntu 22.04–26.04, any SSH user with sudo
- 🔥 **Firewall auto-detection** — firewalld and UFW, one rule per Zabbix address. Anything else, it tells you what to open
- 🔄 **Full host lifecycle** — onboard, update, remove from Zabbix, or uninstall the agent. Anything that deletes needs `--limit` and a confirmation
- 🔐 **Optional encryption** — PSK between the agent and Zabbix
- 🧪 **Dry runs** — `--check --diff` shows what would change first

## 📋 Requirements

```
✓ ansible-core 2.16+
✓ SSH access to target hosts, with sudo
✓ Zabbix 7.0 or 8.0, with an API token
✓ Host groups and templates already set up in Zabbix
```

## 🎮 Usage

```bash
git clone https://github.com/Nextera-Matt/zabbix-ansible-automation.git
cd zabbix-ansible-automation
ansible-galaxy collection install -r requirements.yml

# Make your own inventory, then edit hosts.yml and group_vars
cp -r inventory/example inventory/production

# API token, for this shell only
read -rs ZABBIX_API_TOKEN && export ZABBIX_API_TOKEN

# Preview, then apply
ansible-playbook playbooks/onboard.yml --limit web01.example.com --check --diff
ansible-playbook playbooks/onboard.yml --limit web01.example.com
```

The other playbooks, every variable and exactly what gets changed on a server are in the [full guide](docs/guide.md).

> ⚠️ Groups, templates and macros **replace** what the host has in Zabbix. Dropping a template also clears its history.

## 🔄 How It Works

Two small roles: `zabbix_agent` works on the server, and `zabbix_host` only talks to the Zabbix API. Run it again and it only changes what needs changing.

This is a rewrite, and so far it has only been tested against a mock Zabbix API, not a live server. Try it on a test box first.

## 🛠️ Stack

<p align="center">
  <img src="https://img.shields.io/badge/Ansible-EE0000?style=for-the-badge&logo=ansible&logoColor=white" />
  <img src="https://img.shields.io/badge/Zabbix-CC2936?style=for-the-badge&logo=zabbix&logoColor=white" />
  <img src="https://img.shields.io/badge/Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black" />
</p>

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file.

## 📬 Support

<div align="center">

[![GitHub Issues](https://img.shields.io/github/issues/Nextera-Matt/zabbix-ansible-automation)](https://github.com/Nextera-Matt/zabbix-ansible-automation/issues)

[Open an Issue](https://github.com/Nextera-Matt/zabbix-ansible-automation/issues) • [Visit Portfolio](https://matthodges.uk)

</div>

---

<div align="center">

**Made by [Matt Hodges](https://matthodges.uk)**

</div>
