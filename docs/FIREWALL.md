# Firewall

FroodzOS 0.5 runs a small default-deny nftables firewall for incoming connections.  It is meant
for the laptop on a home, office or cafe network: other devices cannot start connections to the
laptop, while the laptop can still use the network normally.  The rules live in
`/etc/froodzos/firewall.nft` (one table, `inet froodzos`) and are loaded once at boot by
`fz-firewall.service` before NetworkManager starts.

## What is blocked

All new incoming connections from other devices are dropped, except the list under "What works".
That includes SSH (22), remote desktop/VNC/RDP servers, Samba/Windows file sharing, KDE Connect,
LocalSend, Warpinator, web servers, and any other server you start on the laptop.  Invalid
packets are dropped.  The final drop rule has the single packet counter in the ruleset, so all
other blocked traffic is counted there.

The firewall filters only the input hook.  It does not install a forward chain and does not flush
other tables: Waydroid's own nft/iptables rules, its masquerade and any forwarding are left alone,
so Android apps keep their networking.  An `accept` in another table (Waydroid's, for example)
does not override our drop; the rules for `waydroid0` are repeated in our input chain on purpose.

## What works

* Outgoing connections of every kind, and replies to them (established/related).
* Loopback traffic.
* Wi-Fi through NetworkManager, including DHCPv4 replies and DHCPv6 replies from `fe80::/10`.
* IPv6 neighbour discovery, router advertisements, packet-too-big, time-exceeded, parameter-problem
  and destination-unreachable messages, plus MLD; IGMP for IPv4 multicast groups.
* Ping (ICMP echo-request) for IPv4 and IPv6, limited to 10 per second with a burst of 20.
* mDNS discovery (`udp 5353` to `224.0.0.251` and `ff02::fb`), so network printers are found.
  Printing through CUPS still works because the laptop connects out to the printer.
* Waydroid's bridge `waydroid0`: DNS on tcp/udp 53 and DHCP on udp 67 only.  Port 22 and every
  other port on `waydroid0` are dropped.

## Seeing the state

```
sudo fz-firewall status     # firewall: ON (table inet froodzos loaded, input policy drop)
sudo fz-firewall check      # same line; exit 0 only when the table and policy drop are loaded
sudo fz-firewall reload     # reload /etc/froodzos/firewall.nft (replaces only table inet froodzos)
sudo nft list table inet froodzos   # see the rules and the drop counter
systemctl status fz-firewall.service
```

`status` and `check` print `firewall: OFF (...)` when the table is missing, the input policy is
not drop, or nft fails; `check` exits non-zero in all those cases.  `nft list` needs root, so run
them with `sudo`; as a normal user they say that root is required instead of guessing.
`reload` replaces only `table inet froodzos`, so loading it twice still leaves one copy and never
touches tables owned by other programs.

If the kernel lacks the nftables modules, nft fails, `fz-firewall.service` fails visibly, the
boot still continues (the unit is only wanted by `multi-user.target`), `status` says
`firewall: OFF` and `check` fails.  No kernel version is hard-coded.

## Stops working, and how to allow one thing

These common features stop working for incoming connections; the laptop can still connect out.
None of the optional lines below is enabled in the shipped ruleset.  The temporary form inserts
a rule at the top of the input chain until the next reload or reboot:

```
# KDE Connect (discovery and file transfer, tcp/udp 1714-1764)
sudo nft insert rule inet froodzos input udp dport 1714-1764 accept
sudo nft insert rule inet froodzos input tcp dport 1714-1764 accept

# Receiving files over the local network with LocalSend (tcp/udp 53317)
sudo nft insert rule inet froodzos input tcp dport 53317 accept
sudo nft insert rule inet froodzos input udp dport 53317 accept

# Receiving files from a simple local web/file server on port 8080
sudo nft insert rule inet froodzos input tcp dport 8080 accept

# Samba / Windows file sharing
sudo nft insert rule inet froodzos input udp dport 137-138 accept
sudo nft insert rule inet froodzos input tcp dport 139 accept
sudo nft insert rule inet froodzos input tcp dport 445 accept

# Screen sharing servers: VNC (Krfb) and RDP
sudo nft insert rule inet froodzos input tcp dport 5900 accept
sudo nft insert rule inet froodzos input tcp dport 3389 accept

# Letting other devices print to a shared CUPS server on this laptop
sudo nft insert rule inet froodzos input tcp dport 631 accept
```

For a permanent change, add the same rule (without `sudo nft insert rule`, for example
`udp dport 1714-1764 accept`) just before `counter drop` in `/etc/froodzos/firewall.nft`, then run
`sudo fz-firewall reload`.  Prefer narrow ports and, where possible, add `ip saddr <subnet>` to
limit who may connect.

## Limits

The ruleset was syntax-checked with `nft -c -f` and its behaviour (blocked incoming TCP, allowed
outgoing connections, ping, mDNS-style rules, `waydroid0` DNS/DHCP versus port 22, repeated loads
and a foreign table) was exercised in throw-away Linux network namespaces.  It is
not yet tested on the laptop with the FroodzOS 0.5 image.

The extra test queue has a `firewall` item for that laptop check. It creates a temporary network
namespace and uniquely named veth pair with unused private addresses, listens on a free high port on
the host side, and tries to connect from the namespace: the connection must be refused and the drop
counter in table `inet froodzos` must rise. As positive controls the host must connect out to a
listener in the namespace and ping from the namespace must be answered. IPv4 is required and IPv6 is
tested when it sets up; missing namespace or veth gives `SKIP`. It never changes, flushes, reloads or
stops the firewall, never touches NetworkManager profiles or Wi-Fi, asks NetworkManager to ignore only
the temporary interface at runtime without writing a profile, removes leftovers by exact name first,
and removes everything on success, failure, timeout or signal.
