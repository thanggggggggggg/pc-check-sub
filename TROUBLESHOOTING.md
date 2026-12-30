# Troubleshooting: something is missing or does not work

The app never installs anything. It only tells you what is missing. You install
it yourself in the terminal, with the commands on this page.

- The PC belongs to the seller until you pay. Ask before you install something.
- Install everything BEFORE the check, not in the middle of it.
- After each fix: go to the folder and start the app again.

        cd ~/pc-check-usb
        python3.12 check_pc.py


## 1. Find out what is missing

Copy these lines into the terminal. They only look, and change nothing:

        for p in python3.12 sudo nvidia-smi dmidecode firefox \
                 smartctl efibootmgr tpm2_readclock; do
          command -v $p >/dev/null && echo "OK       $p" || echo "MISSING  $p"
        done

The first 5 are needed. The last 3 are only useful: the app works without them.


## 2. Install what is missing

First do this once. It needs the internet:

        sudo apt update

MISSING           TYPE THIS                              RESTART THE PC?
python3.12        sudo apt install python3.12            no
nvidia-smi        see part 3                             yes
dmidecode         sudo apt install dmidecode             no
firefox           sudo snap install firefox              no
smartctl          sudo apt install smartmontools         no
efibootmgr        sudo apt install efibootmgr            no
tpm2_readclock    sudo apt install tpm2-tools            no
stress program    see part 4                             no

All small programs at once:

        sudo apt install dmidecode smartmontools efibootmgr tpm2-tools

The installation itself fails?

"Unable to locate package"    Type: sudo apt update
                              Still there? Type these two lines, try again:
                                sudo add-apt-repository universe
                                sudo apt update
"Could not get lock"          Ubuntu installs updates now. Wait 10 minutes and
                              try again. Do not switch the PC off.
"dpkg was interrupted"        Type: sudo dpkg --configure -a
"Temporary failure            No internet. Connect a cable or Wi-Fi, or connect
resolving"                    your phone with USB and share its internet.
"is not in the sudoers file"  Your account may not install anything. The seller
                              types this in an admin account, with the name of
                              your account in place of NAME. Then log out and
                              log in again:
                                sudo usermod -aG sudo NAME


## 3. The NVIDIA driver does not work

The driver worked on the photo of 2026-12-30. So do not install a new one first.
Type nvidia-smi and look at the answer:

"Driver/library version       An update changed the driver. Restart the PC.
mismatch"                     That is normally enough.
"couldn't communicate with    Restart the PC. Still there? Type these lines,
the NVIDIA driver"            then restart again:
                                sudo apt install linux-headers-$(uname -r)
                                sudo dkms autoinstall
"No devices were found"       The seller checks that the card sits right and
                              that its power cable is connected.
"command not found"           There is no driver. Type this, then restart:
                                sudo ubuntu-drivers install

"ubuntu-drivers: command not found"? Type: sudo apt install ubuntu-drivers-common

Still not working after the restart? Then let the seller repair it:
- This card needs the 'open' driver. This command shows the names. The right one
  ends with -open:  ubuntu-drivers list
- Secure Boot can block the driver. This command shows if it is on:
  mokutil --sb-state

Without the driver, the app cannot check the graphics card. Do not pay then.


## 4. No GPU stress program

The heat test counts only if the graphics card uses 480 W or more in at least
80% of the time. So the program must be a strong one. Take FurMark.

Do this at home, before you go:
1. Open https://geeks3d.com/furmark/downloads/ and download FurMark 2 for Linux,
   64 bit (x86_64, not arm64).
2. Copy the file to the USB stick.

On the new PC:
1. Copy the file to the Home folder. Right-click it, then "Extract Here".
   Does not work? Type: sudo apt install p7zip-full, and try again.
2. Open the new folder. Right-click an empty place, then "Open in Terminal".
3. Type these two lines. Do not write sudo in front:

        chmod +x furmark
        ./furmark --demo furmark-gl --width 1920 --height 1080

4. The picture must move. Look at the watts in a second terminal. Stop this
   command with Ctrl+C:

        nvidia-smi --query-gpu=power.draw,temperature.gpu --format=csv -l 2

5. Less than 480 W? Close FurMark. Start it with a bigger window:
   --width 2560 --height 1440

The app still says "No GPU stress program was found"? Ignore it, if the picture
moves. The app does not find programs that are in your own folders.

You cannot get FurMark? This one is from Ubuntu, but it may be too weak. Look at
the watts, as in step 4:

        sudo apt install glmark2-x11
        glmark2 -b terrain -s 2560x1440 --run-forever


## 5. Other things on the page "Before you start"

THE APP SAYS                        DO THIS
The app reads the parts without     Stop the app. Start it again and type the
full rights                         password. Do not write sudo in front.
The CPU temperature cannot be       Type: sudo modprobe k10temp
read                                Then start the app again.
Linux runs from a USB stick         The seller must install Ubuntu on the SSD.
The app cannot save files in its    Copy the folder pc-check-usb from the stick
folder                              to the Home folder. Start it there.
... signs of use cannot be read     You can go on. The app asks you, or says
                                    what to do. Two examples:
                                    - RAM dates: read the week on the stickers.
                                    - TPM: the seller turns on "AMD fTPM" in
                                      the BIOS, or you accept this point.
serials.txt, line ...               Correct this line in serials.txt, and start
                                    the app again.

ECC of the graphics card is off?    Type: sudo nvidia-smi -e 1
                                    Then restart the PC.
Date or time is wrong?              Settings, System, Date & Time.


## 6. The app does not start, or stops

THE TERMINAL SAYS                   DO THIS
can't open file ... check_pc.py     Wrong folder. Type: cd ~/pc-check-usb
Start the app without sudo          Type: python3.12 check_pc.py
sudo did not start the reader       Wrong password, or your account may not use
                                    sudo: see the end of part 2.
The app already runs in another     Look for the other terminal. Type the
terminal                            password there, or type: fg
Open this address in the browser    Copy the address into Firefox, on this PC.

THE PAGE SAYS                       DO THIS
This link is old                    Type the start command again.
The app cannot read the parts of    Press "Stop". Type the start command again,
this PC                             then press "Go on".
The app made a mistake              The same. Your saved answers are still
                                    there.


## 7. The heat test has no good result

THE APP SAYS                        DO THIS
GPU was not under full load         The stress program is too weak, or its
                                    window was hidden. See part 4, step 5.
GPU was under full load for only    Start the stress program first. Close it
...% of the test                    only when the app says that the test is done.
The heat test was paused, or the    Close other programs. Do not press Ctrl+Z.
CPU was not busy enough             Start the heat test again.
CPU reached ... C                   NOT OK means too hot: the seller checks the
                                    cooler. This is a real problem, not a
                                    mistake of the app.


## 8. Do not do this on the day of the check

- Do not change the Linux kernel, also if the seller offers version 7.0. The
  driver can stop working. Kernel 6.8 is fine: the app only asks you for the
  week on the RAM stickers.
- Do not install a new driver if nvidia-smi works.
- Do not install all Ubuntu updates during the check.
- Changed the driver or the kernel after all? Restart the PC, and do the heat
  test again.


## 9. Still missing after all this?

"Go on without them" is allowed. The app never shows an unchecked thing as OK: if
something needed is missing, the result is NOT COMPLETE. Show the page to the
seller, and do not pay before the point is solved.

The app does not start at all? Use the old tool: START-HERE.md, part 7.
