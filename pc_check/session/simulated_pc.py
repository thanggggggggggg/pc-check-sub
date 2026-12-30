"""A simulated PC: it answers like the reader, from one snapshot and one heat test."""


class SimulatedPC:
    """For the practice checks, the comparison and the tests. 'heat_test' can be None, if nobody starts one.

    'measurements' is how many the app makes in a whole heat test. The samples are spread over all of them, in their order.
    Without it, each measurement plays the next sample. After the last sample, this one stays.
    """

    def __init__(self, readings, heat_test=None, measurements=None):
        self.readings, self.heat_test, self.measurements, self.played = readings, heat_test, measurements, 0

    def heat_test_starts(self):
        """The next sample is the first one again, also if the last test was stopped."""
        self.played = 0

    def ask(self, name):
        if name == "heat_sample" and self.heat_test:
            samples = self.heat_test["samples"]
            place = self.played * len(samples) // (self.measurements or len(samples))
            self.played += 1
            return {"value": samples[min(place, len(samples) - 1)]}
        if name == "system_log" and self.played:        # the log during the heat test
            log = self.heat_test["system_log"]
            return {"missing": "The system log could not be read"} if log is None else {"value": log}
        self.played = 0         # a new measurement: the heat test is over
        return self.readings.get(name, {"missing": "The simulated PC does not have this value"})

    def close(self):
        """There is no program to end."""
