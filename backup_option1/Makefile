KRC     := krc
CC      := gcc
CFLAGS  := -O2 -Wall -Wextra -Wno-unused-function
LDFLAGS := -lX11 -lGL -ldl -lm -lpthread -no-pie

BUILD   := build
TARGET  := spicy_player

.PHONY: all clean run

all: $(TARGET)

$(BUILD)/player_core.o: src/player_core.kr src/font_data_16.kr src/font_data_24.kr src/font_data_32.kr
	@mkdir -p $(BUILD)
	$(KRC) --arch=x86_64 --target=linux --freestanding --emit=obj src/player_core.kr -o $(BUILD)/player_core.o

$(TARGET): $(BUILD)/player_core.o src/platform.c
	$(CC) $(CFLAGS) src/platform.c $(BUILD)/player_core.o -o $(TARGET) $(LDFLAGS)

run: $(TARGET)
	./$(TARGET) ./tracks

clean:
	rm -rf $(BUILD) $(TARGET)
