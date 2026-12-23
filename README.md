# Zabbix agent onboarding with Ansible

Installs the Zabbix agent on Linux servers and registers them in Zabbix, so that a new server is monitored after one command.

This is a clean rewrite of automation I built for work. It has **not been run against a live Zabbix server in this form**. The tests use a mock Zabbix API and injected host facts. Try it on one test server first.

It does two jobs, in two small roles:

- `zabbix_agent` works on the server: package repository, agent, configuration, firewall rule.
- `zabbix_host` works only with the Zabbix API: groups, templates, macros, proxy, encryption.

## Requirements

- ansible-core 2.16 or newer on the control node, and SSH access with sudo to the servers.
- Zabbix 7.0 or 8.0, with an API token.
- Host groups, templates and any proxy must already exist in Zabbix.

| Distribution | Releases |
| --- | --- |
| RHEL, AlmaLinux, Rocky Linux, Oracle Linux | 8, 9, 10 |
| CentOS Stream | 9, 10 |
| Debian | 12, 13 |
| Ubuntu | 22.04, 24.04, 26.04 |

x86_64 and arm64, with systemd. Release 8 systems ship Python 3.6, which newer Ansible cannot manage. Use ansible-core 2.16 for those.

Debian and Ubuntu servers need `python3-apt`, which most images include.

## Quick start

```bash
git clone https://github.com/Nextera-Matt/zabbix-ansible-automation.git
cd zabbix-ansible-automation
ansible-galaxy collection install -r requirements.yml

cp -r inventory/example inventory/production
```

Edit `inventory/production/hosts.yml` and `inventory/production/group_vars/monitored_servers/main.yml`. Git ignores everything under `inventory/` except the example.

Give the API token in one of two ways:

```bash
# Either for this shell only
read -rs ZABBIX_API_TOKEN && export ZABBIX_API_TOKEN

# Or in an encrypted file. Add --ask-vault-pass to the commands below.
cd inventory/production/group_vars/monitored_servers
cp vault.yml.example vault.yml && "${EDITOR:-vi}" vault.yml && ansible-vault encrypt vault.yml
cd -
```

Preview, then apply to one server:

```bash
ansible-playbook playbooks/onboard.yml --limit web01.example.com --check --diff
ansible-playbook playbooks/onboard.yml --limit web01.example.com
```

On a server without the agent, a dry run stops after the repository step and says so. It cannot preview files that belong to a package that is not there yet.

## Playbooks

| Playbook | What it does | Connects to the server |
| --- | --- | --- |
| `onboard.yml` | Installs the agent and registers the host | Yes |
| `update_host.yml` | Changes groups, templates and macros in Zabbix | No |
| `remove_host.yml` | Deletes the host **and its history** from Zabbix | No |
| `uninstall_agent.yml` | Removes the `zabbix-agent` package | Yes |

The two that delete things need `--limit` and a confirmation:

```bash
ansible-playbook playbooks/remove_host.yml --limit web01.example.com -e zabbix_host_remove_confirm=true
ansible-playbook playbooks/uninstall_agent.yml --limit web01.example.com -e zabbix_agent_uninstall_confirm=true
```

`onboard.yml` also takes `--tags agent` or `--tags register` to run half of the job.

### Lists replace, they do not add

`zabbix_host_groups`, `zabbix_host_templates` and `zabbix_host_macros` describe the full wanted state. If you set one, Zabbix ends up with exactly that list. A template that is not in the list is unlinked **and its items and history are cleared**. If you leave a variable unset, Zabbix keeps what it has.

## Example output

Registering the example host against the mock API, last part of the run:

```text
TASK [zabbix_host : Look up the host in Zabbix] ********************************
ok: [web01.example.com]

TASK [zabbix_host : Remember the result] ***************************************
ok: [web01.example.com]

TASK [zabbix_host : Require at least one group for a new host] *****************
ok: [web01.example.com]

TASK [zabbix_host : Create or update the host] *********************************
changed: [web01.example.com]

PLAY RECAP *********************************************************************
web01.example.com          : ok=11   changed=1    unreachable=0    failed=0    skipped=0    rescued=0    ignored=0
```

## Variables

Required: `zabbix_agent_server` and `zabbix_host_api_url`, plus the token. A new host also needs `zabbix_host_groups`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `zabbix_agent_version` | `"7.0"` | Release series, `"7.0"` or `"8.0"` |
| `zabbix_agent_package_state` | `present` | `latest` upgrades an installed agent |
| `zabbix_agent_manage_repo` | `true` | Configure the Zabbix package repository |
| `zabbix_agent_server` | `[]` | Addresses, CIDR ranges or names allowed to query the agent |
| `zabbix_agent_server_active` | `zabbix_agent_server` without ranges | Where active checks go. `[]` turns them off |
| `zabbix_agent_hostname` | `inventory_hostname` | Host name in the agent configuration |
| `zabbix_agent_listen_port` | `10050` | Agent port |
| `zabbix_agent_psk_identity`, `zabbix_agent_psk` | empty | Set both to encrypt agent traffic |
| `zabbix_agent_manage_firewall` | `true` | Add a firewall rule |
| `zabbix_agent_firewall_sources` | `zabbix_agent_server` | IP addresses or CIDR ranges for the rule. Set it when the server list has DNS names |
| `zabbix_agent_firewalld_zone` | default zone | firewalld zone for the rule |
| `zabbix_agent_uninstall_confirm` | `false` | Must be true to uninstall |
| `zabbix_host_api_url` | empty | Zabbix frontend URL, `https://` only |
| `zabbix_host_api_token` | `$ZABBIX_API_TOKEN` | API token |
| `zabbix_host_api_validate_certs` | `true` | Verify the TLS certificate |
| `zabbix_host_no_log` | `true` | Hide API task results |
| `zabbix_host_name` | the agent host name | Host name in Zabbix |
| `zabbix_host_ip` | default IPv4 address | Address Zabbix connects to. Set it for servers behind NAT |
| `zabbix_host_dns` | empty | Used to connect when `zabbix_host_ip` is empty |
| `zabbix_host_port` | the agent port | Port Zabbix connects to |
| `zabbix_host_proxy` | empty | Proxy that monitors the host. Empty keeps the current setting |
| `zabbix_host_psk_identity`, `zabbix_host_psk` | the agent values | Key stored in Zabbix |
| `zabbix_host_groups` | unset | Every host group |
| `zabbix_host_templates` | unset | Every linked template |
| `zabbix_host_macros` | unset | Every host macro: `macro`, `value`, optional `description` and `type` |
| `zabbix_host_remove_confirm` | `false` | Must be true to remove a host |

## What changes on a server

`onboard.yml` makes these changes and no others:

1. Adds the official Zabbix repository, with signature checks on. That is `/etc/yum.repos.d/zabbix.repo`, or `/etc/apt/sources.list.d/zabbix.sources` and its key in `/etc/apt/keyrings`. On Debian and Ubuntu it installs `python3-debian`, which Ansible needs for this.
2. Installs the `zabbix-agent` package and its dependencies.
3. Writes `/etc/zabbix/zabbix_agentd.conf`. A file it replaces is kept beside it as a timestamped backup.
4. Creates `/etc/zabbix/zabbix_agentd.d` if it is missing. Files in it are left alone, so put local settings there.
5. With PSK, writes `/etc/zabbix/zabbix_agentd.psk`, readable by root and the `zabbix` group.
6. Enables and starts the `zabbix-agent` service, and restarts it when something above changed.
7. If firewalld or ufw is active, adds one rule per source address for the agent port.

It does not remove packages, touch SSH keys or SSH rules, or edit iptables or nftables. It stops before changing anything if it finds Zabbix agent 2, because both agents want the same port. On Debian and Ubuntu it also stops if the Zabbix repository is already configured in another file.

If neither firewalld nor ufw is active, or both are, the role prints the port and addresses to open and carries on.

## Running it again

A second run should report no changes, with these exceptions:

- With PSK set, the Zabbix registration always reports a change. The API never returns the key, so the module sends it each time.
- Zabbix does not return the value of a `secret` macro either. To change one, change its `description` as well.
- `zabbix_agent_package_state: latest` changes when a new package is out.

A host that someone disabled in Zabbix stays disabled.

## Design decisions

- **7.0 is the default, not 8.0.** Both are LTS. An agent must not be newer than its server, so 7.0 works with either. Set `"8.0"` once your servers and proxies run it.
- **The classic agent, not agent 2.** The basic Linux checks do not need agent 2's plugins, and one agent keeps the role small.
- **No wrapper script.** The original had a long interactive one. `--limit`, `--check` and `--diff` already do that job, and playbook variables are validated before anything changes.
- **Host-key checking stays on.** Add new servers to `known_hosts` first.
- **HTTPS only for the API**, because the token travels with every request.

## Limitations

- No SELinux changes. A port other than 10050 needs a policy change on enforcing systems.
- Only IPv4 is detected for registration. Set `zabbix_host_ip` for IPv6.
- PSK encryption only, no certificates.
- `uninstall_agent.yml` leaves the configuration, any PSK file, the repository and the firewall rule in place.
- Changing the port or a source address adds a new firewall rule and leaves the old one.

## Tests

```bash
pip install ansible-core ansible-lint
ansible-galaxy collection install -r requirements.yml

ansible-lint
python3 tests/test_playbooks.py
```

The tests need `openssl`, and do not change the machine they run on. They cover:

- the API playbooks, end to end, through the real `community.zabbix` modules and an HTTPS mock on localhost
- the agent configuration, input validation, supported systems, repository addresses and firewall choice

They do not cover installing the package, starting the service or adding a firewall rule. There is no Molecule scenario, because I have not run one.

## Licence

MIT. See [LICENSE](LICENSE).
