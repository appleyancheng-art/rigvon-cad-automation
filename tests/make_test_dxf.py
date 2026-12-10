"""Generate a minimal DXF test drawing with a sample layer and an attributed block."""
from pathlib import Path
import ezdxf


def main() -> None:
    out_path = Path(__file__).parent / "test_base.dxf"
    doc = ezdxf.new("R2018")
    doc.units = ezdxf.units.MM

    # Create a test layer
    doc.layers.add("RV-EQPT", color=3)

    # Create a sample block with attributes (simulating a KNX device block)
    blk = doc.blocks.new(name="RV_TEST_DEVICE")
    blk.add_lwpolyline([(0, 0), (100, 0), (100, 60), (0, 60)], close=True)
    blk.add_attdef("DEV_ID", insert=(10, 35), height=8, dxfattribs={"prompt": "设备编号"})
    blk.add_attdef("DEV_NAME", insert=(10, 15), height=6, dxfattribs={"prompt": "设备名称"})

    msp = doc.modelspace()
    msp.add_line((0, 0), (200, 0), dxfattribs={"layer": "0"})
    blk_ref = msp.add_blockref("RV_TEST_DEVICE", (50, 50), dxfattribs={"layer": "RV-EQPT"})
    blk_ref.add_auto_attribs({"DEV_ID": "KNX-01", "DEV_NAME": "测试调光模块"})

    doc.saveas(out_path)
    print(f"Generated: {out_path}")


if __name__ == "__main__":
    main()
