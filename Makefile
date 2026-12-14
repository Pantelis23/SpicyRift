KRC     := krc
TARGET  := spicy_player
WIN_EXE := spicy_player.exe
FAT_BIN := spicy_player.krbo
APK_OUT := SpicyRift.apk
SRCS    := $(wildcard src/*.kr)

# The key that signs SpicyRift.apk. keys/ is not in the repository and must not be: who has the key can make updates
# of the app. Losing it means that nobody can.
SPICYRIFT_APK_KEY ?= keys/spicyrift.key

.PHONY: all win fat apk clean run check install-desktop FORCE

all: $(TARGET)

$(TARGET): $(SRCS)
	$(KRC) --arch=x86_64 --target=linux --emit=elfexe src/main.kr -o $(TARGET)

win: $(WIN_EXE)

$(WIN_EXE): $(SRCS)
	$(KRC) --arch=x86_64 --target=windows --emit=pe --minimal-imports src/main_win.kr -o $(WIN_EXE)

fat: $(FAT_BIN)

$(FAT_BIN): $(SRCS)
	$(KRC) --targets=linux-x64,win-x64 src/main_fat.kr -o $(FAT_BIN)

apk: $(APK_OUT)

# Always built: make cannot see that SPICYRIFT_APK_KEY names another key than the last time
$(APK_OUT): FORCE $(SRCS) assets/icon.png
	@if [ ! -f "$(SPICYRIFT_APK_KEY)" ]; then echo "error: no signing key $(SPICYRIFT_APK_KEY); another one: make apk SPICYRIFT_APK_KEY=<file>"; \
		echo "  make one for your own builds with: mkdir -p keys && krc --apk-keygen=keys/spicyrift.key"; exit 1; fi
	$(KRC) --emit=apk --arch=arm64 --target=android --apk-min-sdk=21 --apk-v1 \
		--apk-key="$(SPICYRIFT_APK_KEY)" \
		--apk-pkg=org.heniokhos.spicyrift \
		--apk-label=SpicyRift \
		--apk-version-code=16 \
		--apk-version-name=0.8.0-android \
		--apk-icon=assets/icon.png \
		--apk-media-service \
		--apk-perm=READ_MEDIA_AUDIO \
		--apk-perm=READ_EXTERNAL_STORAGE \
		src/main_android_apk.kr -o $(APK_OUT)

check:
	KRC="$(KRC)" WINE="$(WINE)" python3 tests/run_checks.py

run: $(TARGET)
	./$(TARGET) ./tracks

install-desktop: $(TARGET)
	@mkdir -p $(HOME)/.local/share/applications
	@printf '[Desktop Entry]\nType=Application\nName=SpicyRift\nComment=Pure KernRift MP3 & Karaoke Lyrics Player\nPath=%s\nExec=%s/spicy_player %s/tracks\nIcon=%s/assets/icon.png\nTerminal=false\nCategories=AudioVideo;Audio;Player;\nStartupWMClass=SpicyRift\n' "$$(pwd)" "$$(pwd)" "$$(pwd)" "$$(pwd)" > $(HOME)/.local/share/applications/spicyrift.desktop
	@update-desktop-database $(HOME)/.local/share/applications 2>/dev/null || true

clean:
	rm -rf build $(TARGET) $(WIN_EXE) $(FAT_BIN) $(APK_OUT)
