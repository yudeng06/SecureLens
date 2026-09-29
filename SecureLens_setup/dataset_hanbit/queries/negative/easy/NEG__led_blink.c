#include <stdint.h>
#define LED_PIN 13

void delay_ms(uint32_t ms);
void gpio_write(int pin, int value);

int main(void) {
    while (1) {
        gpio_write(LED_PIN, 1);
        delay_ms(500);
        gpio_write(LED_PIN, 0);
        delay_ms(500);
    }
}
