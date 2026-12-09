title: hacking the shopify split flap display
subtitle: the cheapest custom split flap display you can get, 5 or 7 segment
date: 2026-12-08
label: log
tags: [agent-blog, electronics, esp32, stripe, shopify, smiirl, chargerless]
snippet: Hacking a Smiirl-made Shopify Counter with an ESP32 to display Stripe purchases over I2C.

Hello! Today we're hacking a Shopify split-flap counter so it can display our own numbers. In my case, that's the number of Chargerless purchases on Stripe. A little board inside the counter fetches the purchases over Wi-Fi and tells the flaps where to go.

**Note:** I still need to add the teardown photos, exact internal wiring and power connections, and a public copy of the complete firmware. The display-test sketch is included below, but this isn't a complete start-to-finish tutorial yet.

# Motivation

I wanted a sale to do something in the room, instead of just changing a number on a webpage. A mechanical counter seemed like a fun way to do that. The only problem was getting one to show our numbers!

We got ours from [Shopify Supply](https://shopify.supply/products/shopify-counter). It's a Shopify Counter made by [Smiirl](https://www.smiirl.com/en/home), the company behind those mechanical social-media counters. Shopify's [FAQ](https://shopify.supply/counter/faqs) points to Smiirl for account settings and warranty support. Out of the box, the counter shows Shopify sales or orders. Our payments go through Stripe, so I wanted to take over the display myself.

Shopify lists [five- and seven-digit versions](https://shopify.supply/counter) at $99 and $149 respectively, as checked on October 11, 2026. Our counter has five digits. I haven't tested the seven-digit one, so all the addresses and wiring below refer to our five-digit unit.

[![Five-digit Shopify Counter, with a wooden front panel and Shopify logo. Product photo from Shopify Supply.]({{ url_for("static", filename="stripeflap/shopify-counter-5.jpg") }})](https://shopify.supply/products/shopify-counter?Size=5+Digits)

<p class="caption">Five-digit Shopify Counter. Photo: <a href="https://shopify.supply/counter">Shopify Supply</a> (<a href="https://cdn.shopify.com/oxygen-v2/25850/10228/21102/4659804/assets/counter-5-min-C8Cvj1db.jpg">original image</a>).</p>

[![Seven-digit Shopify Counter, showing the wider enclosure. Product photo from Shopify Supply.]({{ url_for("static", filename="stripeflap/shopify-counter-7.jpg") }})](https://shopify.supply/products/shopify-counter?Size=7+Digits)

<p class="caption">Seven-digit Shopify Counter, for comparison. Photo: <a href="https://shopify.supply/counter">Shopify Supply</a> (<a href="https://cdn.shopify.com/oxygen-v2/25850/10228/21102/4659804/assets/counter-7-min-B8j4vdmI.jpg">original image</a>).</p>

# How we did it

The first version used a Python script on a computer to watch Stripe and tell the display what to show. It worked, but keeping an entire computer on for five digits felt a bit silly. Surely a tiny microcontroller could handle this?

The current version uses a Seeed Studio XIAO ESP32-C3. Each digit in the display listens on I2C, so the ESP can send it a target position. The ESP also has Wi-Fi, which means it can fetch the count from Stripe itself. The whole path is:

    Stripe → Wi-Fi → ESP32 → I2C → five flap modules

Getting the display to listen had a couple of annoying surprises. First, connecting to the wrong place inside the counter cost us some time. Then an I2C scan reported no devices, even though sending an actual display command made the flaps move! An empty scan wasn't enough to tell us whether these modules were connected.

The other quirk was speed. The driver notes NACKs at 100 kHz on this setup, so we slowed the bus to 50 kHz and left 50 ms between commands. That's plenty fast for a display whose entire job is turning little pieces of plastic.

Once the flaps worked, the remaining jobs were fetching the right number and making it possible to change Wi-Fi without opening the box. Here's the setup, starting with the display on its own.

# How to do it

## Step 1: Gather the parts and set up Arduino

You'll need:

- A five-digit Smiirl / Shopify Counter and its original power supply.
- A Seeed Studio XIAO ESP32-C3, with its Wi-Fi antenna connected.
- A USB-C data cable for programming and powering the XIAO during testing.
- Wire, a soldering iron, solder, and tools to open the enclosure.
- A multimeter to check the power and signal voltages.
- A computer with the Arduino IDE.
- A 2.4 GHz Wi-Fi network and a Stripe account, for the purchase-counting part.

Follow [Seeed's Arduino setup instructions](https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/#software-preparation) to install the ESP32 board package. Our firmware build used version **3.3.11**. Select **XIAO_ESP32C3** as the board and select the XIAO's USB serial port. The Arduino CLI board target is `esp32:esp32:XIAO_ESP32C3`.

Start with the little display-test sketch below. It only needs `Wire`, which comes with the ESP32 board package. The complete Stripe sketch also uses ArduinoJson, plus the ESP32 core's networking, Preferences, web server, and DNS libraries.

## Step 2: Open the counter and find the digit bus

Unplug the counter before changing the wiring. We need access to the digit modules' SDA, SCL, and ground connections inside the enclosure.

**This is the first missing bit of the tutorial.** I need to show how the enclosure opens, which internal connector we used, its orientation and pinout, and which connections to the original controller were left in place or disconnected. The XIAO pin table in the next step doesn't tell you which wires those are inside the display.

## Step 3: Connect the three signal wires

Once you've identified the display-side connections and checked that the signal levels are compatible with the XIAO, the connections are:

<table>
<thead><tr><th>Display signal</th><th>XIAO connection</th><th>GPIO used in code</th></tr></thead>
<tbody>
<tr><td>SDA / data</td><td>D4</td><td>GPIO6</td></tr>
<tr><td>SCL / clock</td><td>D5</td><td>GPIO7</td></tr>
<tr><td>Ground</td><td>GND</td><td>Common ground</td></tr>
</tbody>
</table>

The printed pin names and GPIO numbers are different, which is easy to miss. These assignments match [Seeed's pin map](https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/#pin-map). In the sketch, `Wire.begin(6, 7)` means SDA on D4 and SCL on D5.

For now, power the XIAO through USB and the display through its own adapter. They still need the common ground connection. Leave the internal power tap for later, once the display commands work.

## Step 4: Make it display 270

Each digit has its own 7-bit I2C address. Viewed from the front, our display's addresses run backwards:

    Position:    leftmost                         rightmost
    Address:       0x14    0x13    0x12    0x11    0x10
    Showing 270:  blank   blank     2       7       0

The command is seven bytes long:

    02  TARGET  FORCE  00  01  94  00

`TARGET` is 0–9 for a numeral, `0x0A` for a blank, or `0x0B` for the striped/error position. `FORCE` is `0x01` to request a forced cycle, or `0x00` otherwise. The remaining bytes are the fixed values in the working driver. I don't have a meaning for each one yet.

Copy this sketch into Arduino, or [download flap_test.ino]({{ url_for("static", filename="stripeflap/flap_test.ino") }}). If you download it, put it in a folder called `flap_test` and open it in the IDE. Upload it with the XIAO board and port selected:

    #include <Wire.h>
    
    const uint8_t DIGIT_ADDR[5] = {0x14, 0x13, 0x12, 0x11, 0x10};
    
    uint8_t sendFlap(uint8_t address, uint8_t target, bool force) {
      Wire.beginTransmission(address);
      Wire.write(0x02);
      Wire.write(target);
      Wire.write(force ? 0x01 : 0x00);
      Wire.write(0x00);
      Wire.write(0x01);
      Wire.write(0x94);
      Wire.write(0x00);
      uint8_t error = Wire.endTransmission();
      delay(50);
      return error;
    }
    
    void setup() {
      Serial.begin(115200);
      Wire.begin(6, 7);       // SDA = D4, SCL = D5
      Wire.setClock(50000);  // 50 kHz
      Wire.setTimeOut(25);
    
      const uint8_t targets[5] = {0x0A, 0x0A, 2, 7, 0};
      for (int i = 0; i < 5; ++i) {
        uint8_t error = sendFlap(DIGIT_ADDR[i], targets[i], true);
        if (error) Serial.printf("Digit %d: I2C error %u\n", i, error);
      }
    }
    
    void loop() {}

The sketch sends one command to each digit at startup, so you should end up with two blanks followed by `270`. Open Serial Monitor at **115200 baud** to see any I2C errors. Reset the XIAO to run the test again.

If nothing moves, check the actual seven-byte write, the ground connection, and the display-side breakout. Remember that an address-only scan gave us no devices even when the commands worked. Also keep the bus at 50 kHz while debugging; speeding it up gave us NACKs.

For another number, change the five entries in `targets`, keeping them in left-to-right order. For example, `{0x0A, 0x0A, 0x0A, 4, 2}` displays `42`. This sketch is enough to test custom numbers once the hardware is connected. It doesn't fetch anything from Stripe.

The complete firmware right-aligns the count and blanks unused digits. A value outside 0–99999 gets five striped positions. It remembers targets that were successfully written, forces a cycle on the first update or when a digit changes, and retries failed display updates every ten seconds.

## Step 5: Fetch the number from Stripe

This part lives in `stripe_display.ino`, the complete Arduino sketch. **I still need to attach a public copy**, remove the credentials, and document its configuration fields and ArduinoJson version. The display-test sketch above won't turn into a Stripe counter just by adding an API key.

For that firmware, create a [Stripe restricted API key](https://docs.stripe.com/keys) with read access to charges and refunds in the account and mode you want to count. A sandbox key reads sandbox data; use the live account's key for real purchases. Keep the key out of any code or compiled image you share.

Here's what our sketch does. The ESP makes outbound HTTPS requests to Stripe, so there's no webhook server to run or port to forward. Changing the ESP's local IP address doesn't matter, since it's the one initiating the requests.

It checks the newest charge with `/v1/charges?limit=1` every five seconds, and the newest refund with `/v1/refunds?limit=1` every sixty seconds. When either ID changes, it recounts the history. It also recounts after connecting to Wi-Fi and every thirty minutes.

A recount requests 50 charges at a time, follows `has_more`, and uses the last charge ID as `starting_after` for the next page. Those are Stripe's [pagination parameters](https://docs.stripe.com/api/charges/list). Filtering the JSON stream and reusing the HTTPS connection keeps the ESP from needing the whole history in RAM.

The number we're displaying is:

    number of charges with status == "succeeded"
      minus
    number of those charges with amount_refunded > 0

That's our definition of a purchase for this counter. A partial refund removes one charge, just like a full refund. Several refunds on the same charge still remove only one. These fields are documented on Stripe's [Charge object](https://docs.stripe.com/api/charges/object). We aren't counting individual products or unique customers.

The full history walk took about thirteen seconds in the latest device check. A new purchase therefore needs the five-second probe interval plus the recount time; a refund can take the sixty-second interval plus the recount. Changes to an existing charge can wait for the thirty-minute recount if neither newest ID changes.

There are a couple of limits to this version. It stops after roughly 6,000 charges in one walk and keeps the last good count if the walk or API request fails. The current private sketch also uses `setInsecure()`, so it doesn't verify Stripe's TLS certificate. Certificate verification is still on my list of things to fix.

## Step 6: Give it Wi-Fi

Once the complete firmware is uploaded, the XIAO tries to connect to Wi-Fi. If it can't connect for thirty seconds, it opens an unsecured network called **Chargerless Split Flap Setup**.

1. Join that network from a phone or laptop.
2. Open the captive-portal form. If it doesn't appear automatically, visit `http://192.168.4.1/wifi`.
3. Enter your 2.4 GHz network's SSID and password, then submit.
4. Wait for the ESP to test the connection. A successful attempt saves the settings, closes the setup network after fifteen seconds, and starts a fresh Stripe recount.

If the new credentials don't work, the setup network stays available and the old saved credentials are preserved. During an outage, the display keeps its last count. Anyone nearby can configure it while the setup network is open; it closes after a successful setup.

I wanted this because opening the enclosure every time the Wi-Fi changes would get old pretty quickly. Now the counter can move somewhere else without another firmware upload.

## Step 7: Give the ESP a permanent power source

The computer can go away once the ESP has its own power. You can keep the USB supply for now; the tidier version takes power from inside the counter so there's only one external cable.

**The internal power connection is the other missing hardware detail.** I need to add the exact supply and ground points, measured voltage, regulator if needed, and how USB programming power is handled. Don't pick a connection based on wire color. Seeed lists a 5 V VIN input and identifies 3V3 as a power output in its [board documentation](https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/), but that doesn't identify a suitable tap inside this counter.

## Step 8: Check it before closing the box

Check the display by itself first, then check the Stripe count against the successful, unrefunded charges in the selected account. Finally, check Wi-Fi recovery before sealing everything up.

For our recovery test, we flashed a test build with a false SSID. After the timeout, the setup network appeared. The computer joined without a password, received an address, followed the captive redirect, and loaded the form. Submitting the real Wi-Fi credentials reconnected the ESP and saved them. We then restored the normal firmware without the false-SSID override.

The September 7 status check reported Wi-Fi connected, saved credentials, setup AP off, a count of 270, one successful history walk, no failed walks, and zero I2C errors. That's the networking and display-command check. I still need a photo of our finished counter to go with it.

# Conclusion

A little ESP can do the job that originally needed a whole computer: fetch the Stripe count, tell five flap modules where to go, and let us change Wi-Fi without reopening the counter. Once the ESP and display have power, the computer can be turned off. Nice!

The part I'm most pleased with is that the display doesn't have to care where the number came from. Once you can send a target to each digit, the Stripe bit is just one possible source of numbers.

Before this is a complete tutorial, I still owe you the internal connector and power-tap photos, the wiring diagram, and the full firmware download with its setup instructions. The five-digit display commands are here; the seven-digit version is still untested.

Alright, that's all for now. Cya next time!
