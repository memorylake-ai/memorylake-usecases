# Draining the queue (notifications)

Owner: Messaging team, Larkspur Pay. Last reviewed 2026-09-14.

If the notifications queue is longer than 200,000 messages, pause marketing sends with notifyctl pause marketing, then add two workers. Password and receipt emails are never paused.
