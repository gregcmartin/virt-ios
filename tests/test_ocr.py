import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import ocr


class OCR(unittest.TestCase):
    def test_lines(self):
        data = ('level page_num block_num par_num line_num word_num left top width height conf text\n'
                '5 1 1 1 1 1 10 20 50 20 95.0 Total\n'
                '5 1 1 1 1 2 80 20 80 30 67.5 $12.34\n'
                '5 1 2 1 1 1 5 80 20 10 80.0 More\n'
                '5 1 2 1 2 1 230 210 20 20 100 Outside\n').replace(' ','\t')
        result=ocr.parse(data,200,100)
        self.assertEqual([line['text'] for line in result['lines']],['Total $12.34','More'])
        self.assertEqual(result['lines'][0]['min_word_confidence'],0.675)
        self.assertEqual(result['lines'][0]['bounds'],dict(x=.05,y=.2,width=.75,height=.3))
