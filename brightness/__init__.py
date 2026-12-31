"""Brightness control: DDC/CI and HDR white level on Windows, DisplayServices
and m1ddc on macOS.

    daemon    long-running adjuster that holds display state in memory
    client    small TCP client the Loupedeck calls; starts the daemon on demand
    protocol  dependency-free wire constants and status codec

Nothing is re-exported, so the bar and client never load the display libraries.
"""
