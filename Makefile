BUILD_DIR  = build
BOARD      = pico_w
PLATFORM   = rp2040
PICO_SDK   = $(CURDIR)/pico-sdk
MOUNT_PATH = $(CURDIR)/RPI-RP2

# picotool is built together with the SDK; fall back to one on PATH
PICOTOOL     ?= $(or $(wildcard $(BUILD_DIR)/_deps/picotool/picotool),picotool)
# Serial port used for the 1200-baud reset fallback
PICO_PORT    ?= /dev/pico-assistant
# Restart the agent container afterwards (its USB device node goes stale when
# the Pico re-enumerates). Set AGENT_RESTART= to skip.
AGENT_RESTART ?= docker restart pico-agent

.PHONY: all clean flash update

all: $(BUILD_DIR)/Makefile
	$(MAKE) -C $(BUILD_DIR) --no-print-directory

$(BUILD_DIR)/Makefile: CMakeLists.txt
	mkdir -p $(BUILD_DIR)
	cd $(BUILD_DIR) && cmake -DPICO_SDK_PATH=$(PICO_SDK) \
	                         -DPICO_BOARD=$(BOARD) \
	                         -DPICO_PLATFORM=$(PLATFORM) \
	                         -G "Unix Makefiles" ..

clean:
	rm -rf $(BUILD_DIR)

flash: $(BUILD_DIR)/main.uf2
	@echo "Waiting for Pico in BOOTSEL mode (up to 30s)..."
	@DEVICE=""; \
	for i in $$(seq 1 30); do \
		DEVICE=$$(lsblk -o NAME,LABEL -rn | awk '$$2=="RPI-RP2"{print "/dev/"$$1}' | head -1); \
		if [ -n "$$DEVICE" ]; then break; fi; \
		sleep 1; \
	done; \
	if [ -z "$$DEVICE" ]; then \
		echo "Error: Pico not found. Hold BOOTSEL and reconnect USB."; \
		exit 1; \
	fi; \
	echo "Found: $$DEVICE"; \
	mkdir -p $(MOUNT_PATH); \
	sudo mount $$DEVICE $(MOUNT_PATH); \
	sudo cp $(BUILD_DIR)/main.uf2 $(MOUNT_PATH)/; \
	sudo sync; \
	sudo umount $(MOUNT_PATH); \
	echo "Flash complete."

# Flash a new build WITHOUT touching BOOTSEL. The running firmware exposes a
# USB reset interface (and a 1200-baud trigger), so the host can reboot it into
# the bootloader, load the new image and start it again.
update: all
	@set -e; \
	if $(PICOTOOL) load -f -x $(BUILD_DIR)/main.uf2; then \
		echo "Updated via picotool."; \
	elif [ -e "$(PICO_PORT)" ]; then \
		echo "picotool failed; resetting via 1200 baud on $(PICO_PORT)..."; \
		stty -F "$(PICO_PORT)" 1200 || true; \
		$(MAKE) --no-print-directory flash; \
	else \
		echo "Error: could not reach the Pico. Check, in this order:"; \
		echo "  1. USB cable / Pico is plugged into this machine"; \
		echo "  2. picotool built with USB support: sudo apt install libusb-1.0-0-dev && rm -rf build && make"; \
		echo "  3. udev rule installed (service/deploy/99-pico-assistant.rules)"; \
		echo "or flash once with BOOTSEL: make flash"; \
		exit 1; \
	fi; \
	if [ -n "$(AGENT_RESTART)" ]; then \
		sleep 3; $(AGENT_RESTART) >/dev/null 2>&1 && echo "Agent restarted." || true; \
	fi
