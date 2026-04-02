# WiFi Manager

A daemonized WiFi management tool that automatically connects to preconfigured networks (like your iPhone hotspot), maintains connectivity, and enables SSH access from connected devices.

## Features

- **Auto-connect**: Automatically connects to networks in priority order
- **Watchdog**: Monitors connectivity and reconnects on network failure
- **Interface selection**: Choose which WiFi interface to use (default: wlan0)
- **Configurable**: JSON-based configuration for multiple networks
- **Logging**: Rotating log files with configurable log levels
- **Daemonized**: Runs as a systemd service

## Requirements

- Python 3.6+
- wpa_supplicant
- iw
- ip (iproute2)
- dhcp-client (or isc-dhcp-client)
- Root privileges (for network operations)

## Installation

```bash
# Copy files to installation directory
sudo cp wifi_manager.py /home/bjorn/wifi-manager/
sudo cp config.json /home/bjorn/wifi-manager/

# Copy systemd service
sudo cp wifi-manager.service /etc/systemd/system/

# Reload systemd
sudo systemctl daemon-reload

# Edit config with your networks
sudo nano /home/bjorn/wifi-manager/config.json
```

## Configuration

Edit `config.json`:

```json
{
  "default_interface": "wlan0",
  "log_level": "INFO",
  "networks": [
    {
      "ssid": "iPhone",
      "psk": "your_iphone_hotspot_password",
      "priority": 1
    },
    {
      "ssid": "HomeWiFi",
      "psk": "your_home_wifi_password", 
      "priority": 2
    }
  ],
  "check_interval": 10,
  "ping_hosts": ["8.8.8.8", "1.1.1.1"]
}
```

| Option | Description | Default |
|--------|-------------|---------|
| `default_interface` | WiFi interface to use | wlan0 |
| `log_level` | Logging level | INFO |
| `networks` | List of WiFi networks | [] |
| `check_interval` | Seconds between connectivity checks | 10 |
| `ping_hosts` | Hosts to ping for connectivity | [8.8.8.8, 1.1.1.1] |

## Usage

### Start the daemon

```bash
sudo systemctl start wifi-manager
```

### Enable on boot

```bash
sudo systemctl enable wifi-manager
```

### View logs

```bash
# Using journalctl
sudo journalctl -u wifi-manager -f

# Or from log file
sudo tail -f /var/log/wifi-manager/wifi-manager.log
```

### Check status

```bash
sudo systemctl status wifi-manager
```

### Stop the daemon

```bash
sudo systemctl stop wifi-manager
```

## Command Line Options

```bash
python3 wifi_manager.py -c /path/to/config.json -i wlan0 --log-level DEBUG
```

| Option | Description |
|--------|-------------|
| `-c, --config` | Path to config file |
| `-i, --interface` | WiFi interface (overrides config) |
| `--log-level` | DEBUG, INFO, WARNING, ERROR |
| `--create-config` | Create default config file |

## How It Works

1. **Startup**: Loads config and attempts to connect to highest priority network
2. **Watchdog**: Periodically pings test hosts to verify internet connectivity
3. **Reconnect**: If connectivity fails, tries to reconnect to any configured network
4. **Routing**: Ensures default route goes through WiFi interface for internet access
5. **Logging**: All events logged to `/var/log/wifi-manager/wifi-manager.log`

## Troubleshooting

### Check interface exists

```bash
ip link show
iw dev
```

### Check wpa_supplicant

```bash
sudo wpa_supplicant -B -i wlan0 -c /tmp/wpa_supplicant_wlan0.conf
```

### Check DHCP

```bash
sudo dhclient -v wlan0
```

### Manual test

```bash
# Run in foreground with debug
sudo python3 -u wifi_manager.py -c config.json --log-level DEBUG
```

## License

MIT License