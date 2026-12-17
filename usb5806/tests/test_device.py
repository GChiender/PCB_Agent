import csv, unittest
from pathlib import Path
from usb5806.circuit import build

class DeviceTest(unittest.TestCase):
    def setUp(self):
        self.parts=build()
        self.u=self.parts["U1"]["nets"]
    def test_captured_pin_table(self):
        with open(Path(__file__).parents[1]/"data/pins.csv") as f:
            rows={int(row['pin']):row['name'] for row in csv.DictReader(f)}
        self.assertEqual(len(rows),100)
        for pin,sym in rows.items():
            primary=sym.split('/')[0]
            n=self.u[pin-1]
            if primary.startswith('VDD') or primary.startswith('PRT_CTL'):
                self.assertEqual(n,primary)
            if primary=='NC': self.assertIsNone(n)
            if primary.startswith('USB'):
                p='UP' if 'UP' in primary else 'P'+primary[-1]
                lane=('TX' if 'TX' in primary else 'RX' if 'RX' in primary else 'D')
                pol='P' if 'DP' in primary else 'N'
                self.assertEqual(n,p+'_'+lane+('_IC' if lane=='TX' else '')+'_'+pol)
        self.assertEqual(self.u[82],'VDD12')
        self.assertEqual(self.u[100],'GND')
    def test_hardware_default(self):
        for pin,ref in ((20,'R2'),(67,'R3'),(68,'R4')):
            self.assertEqual(self.parts[ref]['nets'],[self.u[pin-1],'GND'])
            self.assertEqual(self.parts[ref]['value'],'200k 1%')
        self.assertEqual(self.u[22],'GND')
        for i,pin in enumerate([76,73,66,65]):
            self.assertEqual(self.parts['R'+str(6+i)]['nets'],[self.u[pin-1],'VDD33'])
        self.assertEqual(self.parts['Y1']['nets'][2],self.u[2])
        self.assertIsNone(self.u[3])
    def test_port_map(self):
        for i,pin in enumerate([94,6,13,28,35,43,86]):
            j=self.parts['J'+str(i+1)]['nets']
            self.assertEqual([j[2],j[1]],self.u[pin-1:pin+1])
            self.assertEqual([j[3],j[6]],['GND','GND'])
            for s in (0,1):
                c=self.parts['C'+str(100+i*2+s)]['nets']
                self.assertEqual(c,[self.u[pin+1+s],j[8-s if i else 4+s]])
                self.assertEqual(j[5-s if i else 7+s],self.u[pin+4+s])
            if i==0: self.assertEqual(j[0],'HOST_VBUS')
            else:
                sw=self.parts['U'+str(i+1)]['nets']
                self.assertEqual(sw[:4],['PORT5V','GND']+['PRT_CTL'+str(i)]*2)
                self.assertEqual(sw[5],j[0])
                self.assertNotEqual(j[0],'HOST_VBUS')
