# Procedure: SD card replacement in data loggers

Applies to: NL-DAQ8, NL-DAQ16. Risk level: HIGH (field crew and data recovery).

## 1 Material

Industrial-grade SD card (pSLC, -40 to 85 °C), anti-static wrist strap, configuration backup.

## 2 Steps

1. Stop acquisition from the maintenance console so no write is in progress.
2. Power down the logger, then remove the card.
3. Insert the new card, power up and restore the configuration backup.
4. Copy recoverable records from the old card in the office, never on site.

## 3 Prevention

Most corruption follows repeated power loss during write operations. Check the power
supply history before closing the work order.
