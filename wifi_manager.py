#!/usr/bin/env python3
"""
WiFi Hotspot Manager Daemon
Automatically connects to preconfigured WiFi networks, maintains connectivity,
and enables SSH access from connected devices.
"""

import argparse
import json
import logging
import logging.handlers
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

# Configuration paths
DEFAULT_CONFIG_PATH = "/home/bjorn/wifi-manager/config.json"
DEFAULT_LOG_PATH = "/var/log/wifi-manager/wifi-manager.log"
LOG_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
LOG_BACKUP_COUNT = 3


class WiFiManager:
    """Main WiFi Manager daemon class."""
    
    def __init__(self, config_path: str, interface: str, log_level: str = "INFO"):
        self.config_path = config_path
        self.interface = interface
        self.log_level = log_level
        self.logger = None
        self.config: dict = {}
        self.is_running = False
        self.current_ssid: Optional[str] = None
        self.wpa_supplicant_pid: Optional[int] = None
        
    def setup_logging(self) -> None:
        """Configure logging with file rotation."""
        # Create log directory if it doesn't exist
        log_dir = Path(DEFAULT_LOG_PATH).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        
        # Configure root logger
        self.logger = logging.getLogger("wifi-manager")
        self.logger.setLevel(getattr(logging, self.log_level.upper()))
        
        # File handler with rotation
        file_handler = logging.handlers.RotatingFileHandler(
            DEFAULT_LOG_PATH,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT
        )
        file_handler.setLevel(logging.DEBUG)
        
        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        
        # Formatter
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
        
        self.logger.info("Logging initialized")
        
    def load_config(self) -> bool:
        """Load configuration from JSON file."""
        try:
            with open(self.config_path, "r") as f:
                self.config = json.load(f)
            self.logger.info(f"Loaded config from {self.config_path}")
            return True
        except FileNotFoundError:
            self.logger.error(f"Config file not found: {self.config_path}")
            return False
        except json.JSONDecodeError as e:
            self.logger.error(f"Invalid JSON in config: {e}")
            return False
        except Exception as e:
            self.logger.error(f"Error loading config: {e}")
            return False
            
    def get_interface(self) -> str:
        """Get the WiFi interface to use."""
        # CLI argument takes precedence
        if self.interface:
            return self.interface
        # Fall back to config
        return self.config.get("default_interface", "wlan0")
        
    def get_sorted_networks(self) -> list:
        """Get networks sorted by priority."""
        networks = self.config.get("networks", [])
        return sorted(networks, key=lambda x: x.get("priority", 999))
        
    def is_connected(self) -> bool:
        """Check if we have internet connectivity."""
        ping_hosts = self.config.get("ping_hosts", ["8.8.8.8", "1.1.1.1"])
        
        for host in ping_hosts:
            try:
                result = subprocess.run(
                    ["ping", "-c", "1", "-W", "2", host],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3
                )
                if result.returncode == 0:
                    return True
            except (subprocess.TimeoutExpired, Exception):
                continue
        return False
        
    def get_current_ssid(self) -> Optional[str]:
        """Get current WiFi SSID."""
        try:
            result = subprocess.run(
                ["iwgetid", "-r"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        return None
        
    def get_interface_status(self) -> dict:
        """Get interface status."""
        interface = self.get_interface()
        status = {"up": False, "connected": False, "ssid": None}
        
        try:
            # Check if interface is up
            result = subprocess.run(
                ["ip", "link", "show", interface],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=2
            )
            if result.returncode == 0:
                status["up"] = True
                
            # Check SSID
            ssid = self.get_current_ssid()
            if ssid:
                status["connected"] = True
                status["ssid"] = ssid
                
        except Exception as e:
            self.logger.debug(f"Error getting interface status: {e}")
            
        return status
        
    def disconnect(self) -> bool:
        """Disconnect from current WiFi network."""
        interface = self.get_interface()
        
        try:
            # Kill wpa_supplicant if running
            subprocess.run(["killall", "-9", "wpa_supplicant"],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
            
            # Bring interface down
            subprocess.run(["ip", "link", "set", interface, "down"],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
                          
            self.logger.info("Disconnected from current network")
            return True
        except Exception as e:
            self.logger.warning(f"Error disconnecting: {e}")
            return False
            
    def connect_wpa(self, ssid: str, psk: str) -> bool:
        """Connect to WiFi using wpa_supplicant."""
        interface = self.get_interface()
        
        # Create wpa_supplicant config
        wpa_config = f"""ctrl_interface=DIR=/var/run/wpa_supplicant GROUP=netdev
update_config=1
country=US

network={{
    ssid="{ssid}"
    psk="{psk}"
    key_mgmt=WPA-PSK
    proto=RSN
    pairwise=CCMP
    group=CCMP
}}
"""
        wpa_config_path = f"/tmp/wpa_supplicant_{interface}.conf"
        
        try:
            # Write config
            with open(wpa_config_path, "w") as f:
                f.write(wpa_config)
                
            # Kill existing wpa_supplicant
            subprocess.run(["killall", "-9", "wpa_supplicant"],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
            time.sleep(0.5)
            
            # Bring interface up
            subprocess.run(["ip", "link", "set", interface, "up"],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
            
            # Start wpa_supplicant
            cmd = [
                "wpa_supplicant",
                "-B",  # Background
                "-i", interface,
                "-c", wpa_config_path
            ]
            result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            if result.returncode != 0:
                self.logger.error(f"Failed to start wpa_supplicant")
                return False
                
            # Wait for connection
            time.sleep(3)
            
            # Try to get IP via DHCP
            subprocess.run(["dhclient", "-v", interface],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10)
            
            time.sleep(2)
            
            # Verify connection
            current = self.get_current_ssid()
            if current == ssid:
                self.logger.info(f"Connected to {ssid}")
                return True
            else:
                self.logger.warning(f"Connected but SSID mismatch: {current}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error connecting to WiFi: {e}")
            return False
            
    def connect(self) -> bool:
        """Try to connect to networks in priority order."""
        networks = self.get_sorted_networks()
        
        for network in networks:
            ssid = network.get("ssid")
            psk = network.get("psk")
            
            self.logger.info(f"Attempting to connect to {ssid}...")
            
            if self.connect_wpa(ssid, psk):
                self.current_ssid = ssid
                return True
                
        self.logger.error("Failed to connect to any network")
        return False
        
    def setup_routes(self) -> bool:
        """Setup routing to use WiFi for internet."""
        interface = self.get_interface()
        
        try:
            # Get WiFi IP
            result = subprocess.run(
                ["ip", "addr", "show", interface],
                stdout=subprocess.PIPE,
                text=True
            )
            
            # Check if we have an IP
            if not re.search(r"inet \d+\.\d+\.\d+\.\d+", result.stdout):
                self.logger.warning("No IP address on interface")
                return False
                
            # Make sure we have a default route via WiFi
            # Remove existing default routes
            subprocess.run(["ip", "route", "del", "default"],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
            
            # Add default route (will be added by DHCP automatically)
            self.logger.debug("Routes configured")
            return True
            
        except Exception as e:
            self.logger.error(f"Error setting up routes: {e}")
            return False
            
    def signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        self.logger.info(f"Received signal {signum}, shutting down...")
        self.is_running = False
        
    def watchdog(self) -> None:
        """Watchdog loop to maintain connectivity."""
        check_interval = self.config.get("check_interval", 10)
        
        self.logger.info(f"Starting watchdog (interval: {check_interval}s)")
        
        while self.is_running:
            try:
                # Check connectivity
                if not self.is_connected():
                    self.logger.warning("No internet connectivity, reconnecting...")
                    
                    # Try to reconnect
                    if self.connect():
                        self.setup_routes()
                    else:
                        # Try each network
                        for network in self.get_sorted_networks():
                            ssid = network.get("ssid")
                            self.logger.info(f"Trying {ssid}...")
                            if self.connect_wpa(network.get("ssid"), network.get("psk")):
                                self.setup_routes()
                                break
                else:
                    # Log status periodically
                    ssid = self.get_current_ssid()
                    if ssid != self.current_ssid:
                        self.logger.info(f"Connected to {ssid}")
                        self.current_ssid = ssid
                        
            except Exception as e:
                self.logger.error(f"Watchdog error: {e}")
                
            # Sleep until next check
            for _ in range(check_interval):
                if not self.is_running:
                    break
                time.sleep(1)
                
    def run(self) -> None:
        """Main run loop."""
        self.is_running = True
        
        # Setup signal handlers
        signal.signal(signal.SIGTERM, self.signal_handler)
        signal.signal(signal.SIGINT, self.signal_handler)
        
        self.logger.info(f"WiFi Manager starting on interface {self.get_interface()}")
        
        # Load config
        if not self.load_config():
            self.logger.error("Failed to load config, exiting")
            sys.exit(1)
            
        # Initial connection
        if self.connect():
            self.setup_routes()
        else:
            self.logger.warning("Initial connection failed, starting watchdog anyway")
            
        # Start watchdog
        self.watchdog()
        
        self.logger.info("WiFi Manager stopped")


def create_config(path: str) -> None:
    """Create a default config file."""
    config = {
        "default_interface": "wlan0",
        "log_level": "INFO",
        "networks": [
            {
                "ssid": "iPhone",
                "psk": "yourpassword",
                "priority": 1
            },
            {
                "ssid": "HomeWiFi",
                "psk": "yourpassword",
                "priority": 2
            }
        ],
        "check_interval": 10,
        "ping_hosts": ["8.8.8.8", "1.1.1.1"]
    }
    
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(config, f, indent=2)
    
    print(f"Created config at {path}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="WiFi Hotspot Manager Daemon")
    parser.add_argument("-c", "--config", default=DEFAULT_CONFIG_PATH,
                       help="Path to config file")
    parser.add_argument("-i", "--interface", default="",
                       help="WiFi interface to use (default: wlan0)")
    parser.add_argument("--log-level", default="INFO",
                       choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                       help="Logging level")
    parser.add_argument("--create-config", action="store_true",
                       help="Create default config and exit")
    
    args = parser.parse_args()
    
    if args.create_config:
        create_config(args.config)
        sys.exit(0)
        
    # Check if running as root
    if os.geteuid() != 0:
        print("Error: This tool must be run as root", file=sys.stderr)
        sys.exit(1)
        
    # Initialize and run
    manager = WiFiManager(
        config_path=args.config,
        interface=args.interface,
        log_level=args.log_level
    )
    
    manager.setup_logging()
    manager.run()


if __name__ == "__main__":
    main()