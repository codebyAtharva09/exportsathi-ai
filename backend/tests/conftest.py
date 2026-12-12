"""Tests never use the network: the background checks of official sites are off, and rates come from the shipped ICEGATE table."""
import os

os.environ["LIVE_CHECKS"] = "false"
