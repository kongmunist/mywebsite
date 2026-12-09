title: "Programming an ATtiny85V using an Arduino"
date: 2024-02-02
label: log
tags: [electronics, arduino]
snippet: "Blink & SoftwareSerial & ADC, oh my!"

Hello! Today I'm gonna walk you through uploading code to an ATtiny using an Arduino. This was my first time programming a microcontroller off-board, and I got most of the process following [this video](https://www.youtube.com/watch?v=TUlzOD9T3nI). But that video was not sufficient alone, so I'll be describing some of the extra steps in this post.

{{ add_pic("ard2attiny/0.jpeg", "", alt="ATtiny85V chip on a breadboard next to a blue Arduino Uno board") }}

# Ingredients

You'll need an ATtiny25/45/85 chip, Arduino, 6 jumper wires, a resistor + LED, and maybe a 10uF capacitor. 

# Prepping the Arduino

First we must flash the Arduino with the ArduinoISP sketch (found in File->Examples->11.ArduinoISP). We are using the "old style" wiring, so also uncomment line 81 in this sketch. 

{{ add_pic("ard2attiny/1.png", "", alt="Arduino IDE File menu open to Examples with 11.ArduinoISP highlighted") }}

We're not going to program the Arduino again, so go ahead and switch the target board to "ATtiny25/45/85" in Tools. If you don't have this option in your boards, follow the instructions in the [ATtiny repo](https://github.com/SpenceKonde/ATTinyCore/blob/v2.0.0-devThis-is-the-head-submit-PRs-against-this/Installation.md). 

Change the programmer to "Arduino as ISP" as in the image below, and we'll be ready to go. 

{{ add_pic("ard2attiny/2.png", "", alt="Arduino IDE Tools menu showing ATtiny85 board settings and Programmer set to Arduino as ISP") }}

# Wiring the ATtiny

Now we're going to need those jumpers. Follow this wiring diagram from the video above so we can upload code to the ATtiny

{{ add_pic("ard2attiny/3.jpeg", "[source](https://www.youtube.com/watch?v=TUlzOD9T3nI)", alt="Wiring diagram connecting an Arduino Uno as an ISP programmer to an ATtiny85 microcontroller") }}

To do the Blink sketch properly, we need to add the LED and resistor across PB0 and GND. Make sure the longer (positive) leg of the LED is on PB0. 

{{ add_pic("ard2attiny/4.jpeg", "", alt="Breadboard with the ATtiny wired to jumper cables plus a red LED and resistor for the Blink test") }}

# Uploading Blink

If this is the first time your ATtiny is being used or you've changed any build settings, you'll need to hit Tools->Burn Bootloader. This should work with no errors, but if you get one, make sure you've uncommented that "old style wiring" line in ArduinoISP and that your wire connections are solid. 

Now, open the Blink example sketch. Change all instances of `LED_BUILTIN` to 0, then upload the sketch. If you have no errors, fortune smiles upon thee. Proceed to the next section. 

If you instead get an error like `avrdude: stk500_paged_write(): (a) protocol error, expect=0x14, resp=0x10`, you'll need to place a >10uF capacitor across the RESET and GND pins of the Arduino to temporarily disable the RESET button. Put it in and hit upload again, and your ATtiny should start to blink. Woohoo!

# Uploading SoftwareSerial

To test any non-visual functionality, we're going to want to print debug messages over Serial. While we can't do Serial in the ATtiny hardware, we can include the SoftwareSerial library and do it anyway. The following code is derived from an example on this [guide](https://www.instructables.com/ATtiny85-ATtiny84-Analog-Pins-Serial-Communication/), but you can use the sketch in Examples->SoftwareSerial also. 

{{ add_pic("ard2attiny/5.png", "SoftwareSerial example works, though the pin numbers are all new to me") }}

## Sus method

If the ATtiny uses SoftwareSerial, you can route the TX physical pin to the Arduino's TX pin and open the Serial monitor. You should see random noise characters, but if you hold down the RESET button, you can get messages from the ATtiny to show up.

{{ add_pic("ard2attiny/6.png", "Fine for words, but holding down the RESET messed with my ADC values.") }}

The ATtiny's messages are scrambled when we receive them over Serial because the Arduino also uses the RX/TX pins and they're physically routed to the UART->USB converter chip. By holding down the RESET, we disable the Arduino and get to see the ATtiny messages without any problems.

## Less sus method

The proper way is to get an FTDI Friend or other UART->USB converter and receive messages using that instead. 

{{ add_pic("ard2attiny/7.jpeg", "", alt="Adafruit FTDI Friend USB-to-serial adapter product listing") }}

If you go this route, the ATtiny's TX goes into the FTDI Friend's  RX, and the GNDs are connected. The port will have to be changed, and the messages will be received just fine. 

{{ add_pic("ard2attiny/8.jpeg", "", alt="FTDI Friend plugged into USB with jumper wires connected to its RX and GND pins") }}

# Trying out the ADC

The ATtiny85 is big enough to fit a lot of the Arduino helper functions, so the `analogRead` function just works like normal. You will need to be careful to pick a pin which can receive analog, so be sure to check. Here's my code to read from pin 2 and print it to Serial. 

<!-- HTML generated using hilite.me --><div style="background: #ffffff; overflow:auto;width:auto;border:solid gray;border-width:.1em .1em .1em .8em;padding:.2em .6em;"><pre style="margin: 0; line-height: 125%"><span style="color: #557799">#include &quot;SoftwareSerial.h&quot;</span>
<span style="color: #008800; font-weight: bold">const</span> <span style="color: #333399; font-weight: bold">int</span> LED <span style="color: #333333">=</span> <span style="color: #0000DD; font-weight: bold">0</span>; 
<span style="color: #008800; font-weight: bold">const</span> <span style="color: #333399; font-weight: bold">int</span> ANTENNA <span style="color: #333333">=</span> <span style="color: #0000DD; font-weight: bold">3</span>;
<span style="color: #008800; font-weight: bold">const</span> <span style="color: #333399; font-weight: bold">int</span> Rx <span style="color: #333333">=</span> <span style="color: #0000DD; font-weight: bold">2</span>; 
<span style="color: #008800; font-weight: bold">const</span> <span style="color: #333399; font-weight: bold">int</span> Tx <span style="color: #333333">=</span> <span style="color: #0000DD; font-weight: bold">4</span>;
SoftwareSerial <span style="color: #0066BB; font-weight: bold">mySerial</span>(Rx, Tx);
<span style="color: #333399; font-weight: bold">int</span> valu <span style="color: #333333">=</span> <span style="color: #0000DD; font-weight: bold">0</span>; <span style="color: #888888">// variable to store antenna readings</span>

<span style="color: #333399; font-weight: bold">void</span> <span style="color: #0066BB; font-weight: bold">setup</span>(){
    pinMode(LED, OUTPUT); <span style="color: #888888">// tell Arduino LED is an output</span>
    pinMode(ANTENNA, INPUT);
    pinMode(Rx, INPUT);
    pinMode(Tx, OUTPUT);
    mySerial.begin(<span style="color: #0000DD; font-weight: bold">4800</span>); <span style="color: #888888">// send serial data at 9600 bits/sec</span>
}

<span style="color: #333399; font-weight: bold">void</span> <span style="color: #0066BB; font-weight: bold">loop</span>() {
    valu <span style="color: #333333">=</span> analogRead(ANTENNA); <span style="color: #888888">// read the ANTENNA</span>
    mySerial.println(valu); <span style="color: #888888">// send the value to Serial Monitor, ^Cmd-M</span>
    digitalWrite(LED, HIGH); <span style="color: #888888">// turn LED ON</span>
    delay(<span style="color: #0000DD; font-weight: bold">10</span>); digitalWrite(LED, LOW); <span style="color: #888888">// turn off</span>
}
</pre></div>


{{ add_pic("ard2attiny/9.png", "ADC readings plotted over time") }}

# Have fun!

Hopefully you know the basics. As [DeepBlueMbedded](https://www.youtube.com/watch?v=7bZg_GzUbHI&t=1771s) said, you're basically done once you get blinking.

{{ add_pic("ard2attiny/10.png", "", alt="DeepBlueMbedded video whiteboard: get the datasheet and blink an LED to start with any microcontroller") }}
