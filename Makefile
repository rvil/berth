PREFIX ?= $(HOME)/.local
PLIST := $(HOME)/Library/LaunchAgents/com.rvil.berth.reap.plist

install:
	mkdir -p $(PREFIX)/bin
	ln -sf $(CURDIR)/berth $(PREFIX)/bin/berth

test:
	python3 -m unittest discover -s tests -v

install-launchd:
	mkdir -p $(HOME)/Library/LaunchAgents
	sed "s|__BERTH__|$(CURDIR)/berth|" launchd/com.rvil.berth.reap.plist > $(PLIST)
	launchctl unload $(PLIST) 2>/dev/null || true
	launchctl load $(PLIST)

uninstall-launchd:
	launchctl unload $(PLIST) 2>/dev/null || true
	rm -f $(PLIST)

.PHONY: install test install-launchd uninstall-launchd
