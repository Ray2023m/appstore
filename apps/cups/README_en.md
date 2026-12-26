# CUPS Print Server

Docker CUPS print server (ydkn/cups). Web interface on port 631, admin account `admin`, password set at install time.

Add a WiFi printer: open http://server-ip:631, Administration, Add Printer, choose a network printer or enter an IPP address (e.g. ipp://printer-ip/ipp/print), pick the matching driver or Generic IPP Everywhere.

Behind a reverse proxy with authentication it can accept remote print jobs. Configuration persists in the data directory.
