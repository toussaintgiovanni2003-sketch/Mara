import json
import math
from datetime import date

import pytest

from mara.hub import terrain_sample


def fake_gdal(monkeypatch, values):
    def run(*command, input_text=None):
        if command[0] == "gdalinfo":
            return json.dumps({
                "driverShortName": "GTiff", "size": [4, 4],
                "geoTransform": [-61.002, 0.001, 0, 45.0015, 0, -0.001],
                "bands": [{"unit": "m", "noDataValue": -9999}],
            })
        if command[0] == "gdalsrsinfo":
            return "EPSG:4326\n"
        assert command[0] == "gdallocationinfo"
        assert input_text == "1 1\n0 1\n2 1\n1 0\n1 2\n"
        return "".join(f"{value}\n" for value in values)

    monkeypatch.setattr(terrain_sample, "run_gdal", run)


def test_sample_dem_uses_local_horizontal_distances(tmp_path, monkeypatch):
    raster = tmp_path / "fictional-dem.tif"
    raster.touch()
    fake_gdal(monkeypatch, [100, 90, 110, 120, 80])
    result = terrain_sample.sample_dem(raster, 45, -61.0005, "Fictional DEM", date(2026, 1, 15))
    # At 45 degrees latitude, a WGS84 degree spans about 78.847 km east–west and 111.132 km north–south.
    expected = math.degrees(math.atan(math.hypot(20 / (2 * 78.84684), 40 / (2 * 111.13178))))
    assert result.elevation_m == 100
    assert result.slope_degrees == pytest.approx(expected, abs=1e-5)
    assert result.resolution_m == pytest.approx(111.13178, abs=1e-5)
    assert result.basis == "sample_point"


@pytest.mark.parametrize("nodata", [-9999, float("nan")])
def test_sample_dem_rejects_invalid_neighbor(tmp_path, monkeypatch, nodata):
    raster = tmp_path / "fictional-dem.tif"
    raster.touch()
    fake_gdal(monkeypatch, [100, 90, 110, nodata, 80])
    with pytest.raises(ValueError, match="no-data values"):
        terrain_sample.sample_dem(raster, 45, -61.0005, "Fictional DEM", date(2026, 1, 15))
