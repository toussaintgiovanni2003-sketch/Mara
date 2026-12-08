from pathlib import Path
from tempfile import TemporaryDirectory

from ..models import ReportInput
from .peer import Peer
from .protocol import CheckIn, Receipt


def exchange(sender: Peer, recipient: Peer, packet: CheckIn, *, now: int, drop_receipt: bool = False):
    """Pass serialized packets between trusted endpoints without radio or network I/O."""
    receipt = recipient.receive(
        CheckIn.model_validate_json(packet.model_dump_json()),
        from_peer=sender.identity,
        now=now,
    )
    if not drop_receipt:
        return_receipt(recipient, sender, receipt, now=now)


def return_receipt(source: Peer, destination: Peer, receipt: Receipt, *, now: int):
    destination.accept_receipt(
        Receipt.model_validate_json(receipt.model_dump_json()),
        from_peer=source.identity,
        now=now,
    )


def main():
    with TemporaryDirectory(prefix="mara-transport-") as workspace:
        root = Path(workspace)
        sender = Peer(root / "sender.sqlite3", "sender")
        recipient = Peer(root / "recipient.sqlite3", "recipient")
        packet = sender.queue(
            "recipient",
            ReportInput(name="Sample Household", status="need_help", message="Fictional drill: need water"),
            now=100,
            ttl=60,
        )

        print("After local save:", sender.delivery_state(packet.report_id, now=100))
        exchange(sender, recipient, packet, now=101, drop_receipt=True)
        print("After simulated receipt loss:", sender.delivery_state(packet.report_id, now=101))

        sender = Peer(root / "sender.sqlite3", "sender")
        recipient = Peer(root / "recipient.sqlite3", "recipient")
        for pending in sender.pending(now=102):
            exchange(sender, recipient, pending, now=102)
        print("After retry and recipient receipt:", sender.delivery_state(packet.report_id, now=102))

        recipient.acknowledge(packet.report_id, now=103)
        recipient = Peer(root / "recipient.sqlite3", "recipient")
        for receipt in recipient.pending_receipts(now=104):
            return_receipt(recipient, sender, receipt, now=104)
        print("After explicit acknowledgement:", sender.delivery_state(packet.report_id, now=104))


if __name__ == "__main__":
    main()
