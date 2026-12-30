# PC check: how to prepare, start and finish

The app compares the new PC with your order. It only reads the PC.
It installs nothing, changes nothing and sends nothing.


## 1. Today, before you go

[ ] Open serials.txt in this folder. Fill in the lines that are still empty,
    if you can: CPU DATE, and the WARRANTY of GPU, SSD, UPS and CPU.
    The links to the makers are in serial-guide.html.
    No answer? Leave the line empty. The app asks you later.
[ ] Copy this whole folder to a USB stick.
[ ] Pack: the contract, the seller's handover list, a pen, your phone, a light.
[ ] Ask the seller for these things:
      - the password of the account on the PC (it must be allowed to use sudo)
      - a GPU stress program that is already installed, for example FurMark
      - a photo of the RAM stickers, and one of the CPU top without the cooler
      - all boxes of the parts, and the invoice
      - time to stay with you: the seller opens the PC once during the check


## 2. At the new PC, before you start

[ ] Copy the folder from the stick to the Home folder of the PC.
    Do not start the app from the stick.
[ ] Look at the clock of the PC. Date and time must be right.
[ ] Connect the internet. Only the warranty pages of the makers need it.
[ ] Plug the PC into the UPS, and the UPS into the wall. Let the UPS charge.
[ ] Nobody else is logged in on this PC.
[ ] Open a terminal: press Ctrl+Alt+T. Then type:

        cd ~/pc-check-usb
        nvidia-smi

    You must see the graphics card, 600W, and a 0 below "Volatile Uncorr. ECC".
    "Off" in place of the 0 means that ECC is off. Ask the seller to turn it on.
[ ] Start the GPU stress program once, to see that it works. Close it again.


## 3. Start

In the same terminal, type this. Do not write sudo in front:

        python3.12 check_pc.py

1. Type the password of the account. You do not see it while you type.
2. The page opens in the browser. If not, copy the address from the terminal
   into Firefox.
3. Keep the terminal open. Do not press Ctrl+Z in it.

If the page says that things are missing: "NEEDED" must be solved first.
The page shows the command for it. Stop the app, run the command, start again.
"LOOK AT THIS" is less important. Read it, then you can go on.

To try the page first with a made-up PC, without a password:

        python3.12 check_pc.py --practice


## 4. The check, step by step

1. Numbers. Compare each serial number with the box. Correct what is wrong.
   Copy S/N only, not P/N, Model or EAN.
2. Heat test, 10 minutes. First start the GPU stress program. Its picture must
   move. Then press "Start the heat test". Keep the program running until the
   app says that the test is done. You answer questions during this time.
   Look at the bar at the bottom: "OK so far" is good. For a WARNING, do what
   it says.
3. Look. Questions about the parts that you can see from outside.
4. Papers. The invoice, the promise that all parts are new, the warranties.
5. Battery. Close the stress program and save your work. Switch the wall power
   off for 10 seconds, and on again. The PC must stay on.
6. PC off. This happens only once:
      - Take a photo of the list on the page. Press "Stop the app".
      - Switch the PC off and pull the power plug.
      - The seller takes the parts out. Take a photo of each sticker and part.
      - Start the PC, open a terminal, and type the two lines:

        cd ~/pc-check-usb
        python3.12 check_pc.py

      - Press "Go on", then "Yes, answer now". Use your photos.

You do not know an answer? Choose "Cannot check". Never guess.
You can stop at any time. The same command goes on where you were.
Was a part replaced? Choose "Start again from zero".


## 5. The result

OK             Every answer has proof.
OK, WITH ...   No problem was found. Read the notes before you decide.
NOT OK         Do not accept or pay yet. Show the seller the list on the page.
NOT COMPLETE   Something has no proof yet. Do the open steps on the page.

Press "Accept unchecked" only for a point that nobody can check.


## 6. Before you pay, and before you leave

1. Press "Stop" on the page.
2. Get a second opinion from the old tool. It needs no password:

        python3.12 -m compare --check data/orders/order

   "0 open differences" at the end: both tools say the same.
   A line with OPEN: the tools do not agree. Open the file comparison.html in
   the folder data/orders/order, and find out why before you pay.
3. Copy the whole folder from the Home folder back to the stick, with a new
   name, for example pc-check-result. Do this BEFORE you start the app again,
   because a new start can change the saved answers.
4. Ask the seller to sign the handover list. The 36 months of warranty depend
   on it. Keep this list and every invoice.

The result is in data/orders/order: result.html (for the browser) and
result.txt. The folder has real serial numbers, so do not put it online.


## 7. If something goes wrong

The password is refused       Ask the seller if the account may use sudo.
No page opens                 Copy the address from the terminal into Firefox.
"This link is old"            Type the start command again.
The app or the PC stopped     Type the start command again, then "Go on".
The heat test has no result   Press "Start it" in the bar at the bottom.
The stress program closed     Start it again. If the bar still warns at the
                              end, run the heat test again.

The app does not work at all? Then use the old tool, in the same folder:

        sudo python3 verify_pc.py --ready
        sudo python3 verify_pc.py

It asks its questions in the terminal. It can miss some problems, so:
- Never press Ctrl+Z during its heat test.
- Never type a word like "none" as a serial number.
- Read the P/N on both RAM sticks yourself. It must be TR564G56S446.
- Was a part replaced, or a serial number corrected? Delete the file
  verify_pc_progress.json and start again.
- It can miss a hardware error that is gone from the log at the end.
