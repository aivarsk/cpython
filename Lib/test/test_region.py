"""Tests for gc.region (prototype arena API)."""
import gc
import unittest
import weakref

from test.support import Py_GIL_DISABLED, script_helper

if Py_GIL_DISABLED:
    raise unittest.SkipTest("gc.region is not available in the free-threaded build")


class Node:
    pass


class RegionTestCase(unittest.TestCase):

    def setUp(self):
        self.gc_enabled = gc.isenabled()
        gc.disable()
        gc.collect()

    def tearDown(self):
        gc.collect()
        if self.gc_enabled:
            gc.enable()

    def make_cycle(self):
        obj = Node()
        obj.self = obj
        wr = weakref.ref(obj)
        del obj
        return wr

    def test_exemption_from_generation_collection(self):
        r = gc.region()
        with r:
            wr = self.make_cycle()
        gc.collect()
        self.assertIsNotNone(wr())
        r.collect()
        self.assertIsNone(wr())

    def test_region_collect_returns_count(self):
        r = gc.region()
        with r:
            wr = self.make_cycle()
        n = r.collect()
        self.assertGreater(n, 0)
        self.assertIsNone(wr())

    def test_region_collect_only_touches_own_list(self):
        r = gc.region()
        with r:
            in_region = self.make_cycle()
        outside = self.make_cycle()
        r.collect()
        self.assertIsNone(in_region())
        # the outside cycle is untouched by the region collection
        self.assertIsNotNone(outside())
        gc.collect()
        self.assertIsNone(outside())

    def test_merge_graduates(self):
        r = gc.region()
        with r:
            wr = self.make_cycle()
        r.merge()
        gc.collect()
        self.assertIsNone(wr())

    def test_dealloc_graduates(self):
        def build():
            r = gc.region()
            with r:
                return self.make_cycle()
        wr = build()  # region freed here, objects graduate to gen0
        self.assertIsNotNone(wr())
        gc.collect()
        self.assertIsNone(wr())

    def test_collect_while_active_raises(self):
        r = gc.region()
        with r:
            with self.assertRaises(RuntimeError):
                r.collect()

    def test_merge_while_active_raises(self):
        r = gc.region()
        with r:
            with self.assertRaises(RuntimeError):
                r.merge()

    def test_double_enter_raises(self):
        r = gc.region()
        r.__enter__()
        with self.assertRaises(RuntimeError):
            r.__enter__()
        r.__exit__(None, None, None)

    def test_enter_after_merge_raises(self):
        r = gc.region()
        r.merge()
        with self.assertRaises(RuntimeError):
            r.__enter__()

    def test_nested_regions_raise(self):
        # Regression test: nesting left the inner region's saved alloc
        # target dangling once the outer region was freed (segfault).
        a = gc.region()
        b = gc.region()
        with a:
            with self.assertRaises(RuntimeError):
                b.__enter__()
        del b
        # a is still the intact allocation target
        with a:
            wr = self.make_cycle()
        a.collect()
        self.assertIsNone(wr())

    def test_exception_in_with_restores_target(self):
        r = gc.region()
        with self.assertRaises(ValueError):
            with r:
                raise ValueError
        # allocations after the block are normal heap objects again
        wr = self.make_cycle()
        gc.collect()
        self.assertIsNone(wr())
        # and the region itself is still usable
        self.assertEqual(r.collect(), 0)

    def test_empty_region(self):
        r = gc.region()
        with r:
            pass
        self.assertEqual(r.collect(), 0)
        r.merge()
        r.merge()  # idempotent

    def test_cross_boundary_reference_keeps_alive(self):
        r = gc.region()
        with r:
            obj = Node()
            wr = weakref.ref(obj)
        holder = [obj]  # heap-side reference into the region
        del obj
        r.collect()
        self.assertIsNotNone(wr())
        del holder
        r.collect()
        self.assertIsNone(wr())

    def test_spanning_cycle_reclaimed_only_after_merge(self):
        # A cycle spanning the region boundary is invisible to both
        # collectors until merge graduates the region side.
        r = gc.region()
        heap = Node()
        with r:
            reg = Node()
        heap.partner = reg
        reg.partner = heap
        wh, wr = weakref.ref(heap), weakref.ref(reg)
        del heap, reg
        gc.collect()
        self.assertIsNotNone(wh())
        self.assertIsNotNone(wr())
        r.collect()
        self.assertIsNotNone(wh())
        self.assertIsNotNone(wr())
        r.merge()
        gc.collect()
        self.assertIsNone(wh())
        self.assertIsNone(wr())

    def test_finalizer_resurrection_stays_in_region(self):
        resurrected = []
        r = gc.region()
        with r:
            class Resurrector:
                def __del__(self):
                    resurrected.append(self)
            obj = Resurrector()
            obj.self = obj  # cycle, so only the GC can reclaim it
            wr = weakref.ref(obj)
            del obj
        r.collect()  # __del__ runs and resurrects the object
        self.assertEqual(len(resurrected), 1)
        self.assertIsNotNone(wr())
        # without the resurrection reference the cycle is reclaimed,
        # and __del__ does not run again
        resurrected.clear()
        r.collect()
        self.assertIsNone(wr())
        self.assertEqual(len(resurrected), 0)

    def test_get_objects_blind_while_in_region(self):
        r = gc.region()
        with r:
            marker = Node()
        self.assertFalse(any(o is marker for o in gc.get_objects()))
        r.merge()
        self.assertTrue(any(o is marker for o in gc.get_objects()))

    def test_shutdown_with_active_region(self):
        script_helper.assert_python_ok("-c", """
import gc
r = gc.region()
r.__enter__()
x = {"a": 1}
# interpreter shuts down with the region still active
""")


if __name__ == "__main__":
    unittest.main()
