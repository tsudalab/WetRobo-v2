"""Offline regression for reviewed partial-grid addressing; no arm connection."""
import json
import tempfile
import unittest
from pathlib import Path
import run

class GridAddressing(unittest.TestCase):
    def test_measured_sites_follow_reviewed_origin(self):
        for offset in ([0,0],[1,2]):
            with self.subTest(offset=offset),tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                sites=[{'row':r,'col':c,'centre_m':[r,c,0.4]} for r in range(4) for c in range(3)]
                measurement=root/'placement.json';measurement.write_text(json.dumps({'grid':{'sites':sites}}))
                cfg={'run':folder,'placement_path':str(measurement),'grid_origin_row_col':offset,
                     'source_site':[offset[0]+3,offset[1]+1],'destination_row_col':[offset[0],offset[1]+1]}
                got=run.execute(cfg,'select_carry',root,True)
                self.assertEqual(got['source_m'],[3,1,0.4]);self.assertEqual(got['destination_m'],[0,1,0.4])

if __name__=='__main__':unittest.main()
