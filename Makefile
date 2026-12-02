KRC     := krc
TARGET  := spicy_player
WIN_EXE := spicy_player.exe
FAT_BIN := spicy_player.krbo
SRCS    := $(wildcard src/*.kr)

.PHONY: all win fat clean run

all: $(TARGET)

$(TARGET): $(SRCS)
	$(KRC) --arch=x86_64 --target=linux --emit=elfexe src/main.kr -o $(TARGET)

win: $(WIN_EXE)

$(WIN_EXE): $(SRCS)
	$(KRC) --arch=x86_64 --target=windows --emit=pe src/main_win.kr -o $(WIN_EXE)

fat: $(FAT_BIN)

$(FAT_BIN): $(SRCS)
	$(KRC) --targets=linux-x64,win-x64 src/main_fat.kr -o $(FAT_BIN)

run: $(TARGET)
	./$(TARGET) ./tracks

install-desktop: $(TARGET)
	@mkdir -p $(HOME)/.local/share/applications
	@printf '[Desktop Entry]\nType=Application\nName=SpicyRift\nComment=Pure KernRift MP3 & Karaoke Lyrics Player\nPath=%s\nExec=%s/spicy_player %s/tracks\nIcon=%s/assets/icon.png\nTerminal=false\nCategories=AudioVideo;Audio;Player;\nStartupWMClass=SpicyRift\n' "$$(pwd)" "$$(pwd)" "$$(pwd)" "$$(pwd)" > $(HOME)/.local/share/applications/spicyrift.desktop
	@update-desktop-database $(HOME)/.local/share/applications 2>/dev/null || true

clean:
	rm -rf build $(TARGET) $(WIN_EXE) $(FAT_BIN)
