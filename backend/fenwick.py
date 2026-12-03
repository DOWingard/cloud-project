'''
Fenwick tree (binary indexed tree) used to cache sensor readings by minute.
'''
from array import array


class fenwick:
    '''
    Two Fenwick trees over minute buckets, one adds up the readings and one counts them, so the
    average over any range of minutes is sum / count. Adding a reading and summing a range both
    take O(log n) steps, even when the reading arrives late.
    '''

    def __init__(self, size: int):
        '''
        class constructor

        Args:

            size (int) : number of minute buckets
        '''
        self.size = size
        # index 0 is unused, Fenwick trees start at 1. array uses 8 bytes a slot, a list about 4 times that
        self.sums = array('d', [0.0]) * (size + 1)
        self.counts = array('q', [0]) * (size + 1)

    def add(self, bucket: int, value: float) -> None:
        '''
        Adds one reading to a minute bucket

        Args:

            bucket (int)   : minute bucket, 0 to size - 1
            value  (float) : the reading

        Returns:

            None : the tree is updated in place
        '''
        i = bucket + 1
        while i <= self.size:
            self.sums[i] += value
            self.counts[i] += 1
            i += i & -i # i & -i is the lowest set bit of i, this moves to the next node that covers the bucket

    def prefix(self, bucket: int) -> tuple:
        '''
        Sum and count of buckets 0 to bucket - 1

        Args:

            bucket (int) : first bucket not included

        Returns:

            tuple : (sum, count)
        '''
        total = 0.0
        count = 0
        i = bucket
        while i > 0:
            total += self.sums[i]
            count += self.counts[i]
            i -= i & -i # drops the lowest set bit, this moves to the node covering the buckets before
        return total, count

    def range(self, start: int, end: int) -> tuple:
        '''
        Sum and count of buckets start to end - 1

        Args:

            start (int) : first bucket
            end   (int) : first bucket not included

        Returns:

            tuple : (sum, count)
        '''
        high_sum, high_count = self.prefix(end)
        low_sum, low_count = self.prefix(start)
        return high_sum - low_sum, high_count - low_count
