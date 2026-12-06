KRC     := krc
TARGET  := spicy_player
WIN_EXE := spicy_player.exe
FAT_BIN := spicy_player.krbo
APK_OUT := SpicyRift.apk
SRCS    := $(wildcard src/*.kr)

.PHONY: all win fat apk clean run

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

$(APK_OUT): $(SRCS) assets/icon.png
	$(KRC) --emit=apk --arch=arm64 --target=android --apk-min-sdk=21 --apk-v1 \
		--apk-pkg=org.heniokhos.spicyrift \
		--apk-label=SpicyRift \
		--apk-version-code=15 \
		--apk-version-name=0.7.1-android \
		--apk-icon=assets/icon.png \
		--apk-media-service \
		--apk-perm=READ_MEDIA_AUDIO \
		--apk-perm=READ_EXTERNAL_STORAGE \
		src/main_android_apk.kr -o $(APK_OUT)

run: $(TARGET)
	./$(TARGET) ./tracks

install-desktop: $(TARGET)
	@mkdir -p $(HOME)/.local/share/applications
	@printf '[Desktop Entry]\nType=Application\nName=SpicyRift\nComment=Pure KernRift MP3 & Karaoke Lyrics Player\nPath=%s\nExec=%s/spicy_player %s/tracks\nIcon=%s/assets/icon.png\nTerminal=false\nCategories=AudioVideo;Audio;Player;\nStartupWMClass=SpicyRift\n' "$$(pwd)" "$$(pwd)" "$$(pwd)" "$$(pwd)" > $(HOME)/.local/share/applications/spicyrift.desktop
	@update-desktop-database $(HOME)/.local/share/applications 2>/dev/null || true

clean:
	rm -rf build $(TARGET) $(WIN_EXE) $(FAT_BIN)
