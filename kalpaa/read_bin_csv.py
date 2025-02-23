from __future__ import annotations

# useful for measurementgroup which is a type that has itself in method signatures, avoids having to manually specify the typehint as a string

import re
import numpy
import dataclasses
import typing
import json
import pathlib
import logging
import csv
import deepdog.direct_monte_carlo.dmc_filters
import deepdog.direct_monte_carlo.compose_filter
import deepdog.direct_monte_carlo.cost_function_filter

# import tantri.cli

import pdme
import pdme.util.fast_v_calc
import pdme.measurement
import pdme.measurement.input_types

_logger = logging.getLogger(__name__)

X_ELECTRIC_FIELD = "Ex"
POTENTIAL = "V"


@dataclasses.dataclass
class Measurement:
	dot_measurement: pdme.measurement.DotMeasurement
	stdev: float


@dataclasses.dataclass
class MeasurementGroup:
	measurements: typing.Sequence[Measurement]

	def add(self, other: MeasurementGroup) -> MeasurementGroup:

		# this is probably not conformant to the ideal contract for typing.Sequence
		new_measurements = [*self.measurements, *other.measurements]

		return MeasurementGroup(new_measurements)


class CostFunction:
	def __init__(
		self,
		measurement_type,
		dot_inputs_array,
		actual_measurement_array,
		use_pair_measurement: bool = False,
	):
		"""
		Construct a cost function that uses the measurements.

		:param measurement_type: The type of measurement we're using.
		:param dot_inputs_array: The array of dot inputs.
		:param actual_measurement_array: The actual measurements.
		:param use_pair_measurement: Whether to use pair measurements. (default false)
		"""
		_logger.info(f"Cost function with measurement type of {measurement_type}")
		self.measurement_type = measurement_type
		self.dot_inputs_array = dot_inputs_array
		self.actual_measurement_array = actual_measurement_array
		self.actual_measurement_array2 = actual_measurement_array**2
		self.use_pair_measurement = use_pair_measurement
		if self.use_pair_measurement:
			raise NotImplementedError("Pair measurements are not yet supported")

	def __call__(self, dipoles_to_test):
		if self.measurement_type == X_ELECTRIC_FIELD:
			vals = pdme.util.fast_v_calc.fast_efieldxs_for_dipoleses(
				self.dot_inputs_array, dipoles_to_test
			)
		elif self.measurement_type == POTENTIAL:
			vals = pdme.util.fast_v_calc.fast_vs_for_dipoleses(
				self.dot_inputs_array, dipoles_to_test
			)
		diffs = (
			vals - self.actual_measurement_array
		) ** 2 / self.actual_measurement_array2
		return numpy.sqrt(diffs.mean(axis=-1))


class StDevUsingCostFunction:
	def __init__(
		self,
		measurement_type,
		dot_inputs_array,
		actual_measurement_array,
		actual_stdev_array,
		log_noise: bool = False,
		use_pair_measurement: bool = False,
	):
		"""
		Construct a cost function that uses the standard deviation of the measurements.

		:param measurement_type: The type of measurement we're using.
		:param dot_inputs_array: The array of dot inputs. (may be actually inputses for pair measurements)
		:param actual_measurement_array: The actual measurements.
		:param actual_stdev_array: The actual standard deviations.
		:param use_pair_measurement: Whether to use pair measurements. (default false)
		:param log_noise: Whether to use log noise. (default false but we should probably use it)
		"""
		_logger.info(f"Cost function with measurement type of {measurement_type}")
		self.measurement_type = measurement_type
		self.dot_inputs_array = dot_inputs_array
		self.actual_measurement_array = actual_measurement_array
		self.actual_measurement_array2 = actual_measurement_array**2
		self.actual_stdev_array = actual_stdev_array
		self.actual_stdev_array2 = actual_stdev_array**2

		self.use_log_noise = log_noise
		self.log_actual = numpy.log(self.actual_measurement_array)
		self.log_denom2 = (
			numpy.log(self.actual_stdev_array + self.actual_measurement_array)
			- numpy.log(self.actual_measurement_array)
		) ** 2
		self.use_pair_measurement = use_pair_measurement

	def __call__(self, dipoles_to_test):
		if self.measurement_type == X_ELECTRIC_FIELD:
			vals = pdme.util.fast_v_calc.fast_efieldxs_for_dipoleses(
				self.dot_inputs_array, dipoles_to_test
			)
		elif self.measurement_type == POTENTIAL:
			vals = pdme.util.fast_v_calc.fast_vs_for_dipoleses(
				self.dot_inputs_array, dipoles_to_test
			)

		if self.use_log_noise:
			diffs = ((numpy.log(vals) - self.log_actual) ** 2) / self.log_denom2
		else:
			diffs = (
				(vals - self.actual_measurement_array) ** 2
			) / self.actual_stdev_array2

		return numpy.sqrt(diffs.mean(axis=-1))


# the key for frequencies in what we return
RETURNED_FREQUENCIES_KEY = "frequencies"


def read_dots_json(json_file: pathlib.Path) -> typing.Dict:
	try:
		with open(json_file, "r") as file:
			return _reshape_dots_dict(json.load(file))
	except Exception as e:
		_logger.error(
			f"Had a bad time reading the dots file {json_file}, sorry.", exc_info=e
		)
		raise e


def _reshape_dots_dict(dots_dict: typing.Sequence[typing.Dict]) -> typing.Dict:
	ret = {}
	for dot in dots_dict:
		ret[dot["label"]] = dot["r"]
	return ret


BINNED_HEADER_REGEX = r"\s*APSD_(?P<measurement_type>\w+)_(?P<dot_name>\w+)_(?P<summary_stat>mean|stdev)\s*"
PAIR_MEASUREMENT_BINNED_HEADER_REGEX = r"\s*CPSD_(?P<cpsd_type>correlation|phase)_(?P<measurement_type>\w+)_(?P<dot_name>\w+)_(?P<dot_name2>\w+)_(?P<summary_stat>mean|stdev)\s*"


@dataclasses.dataclass
class ParsedBinHeader:
	original_field: str
	measurement_type: str
	summary_stat: str
	dot_name: str
	# only used for pair measurements
	dot_name2: typing.Optional[str] = None
	cpsd_type: typing.Optional[typing.Literal["correlation", "phase"]] = None

	@property
	def pair(self) -> bool:
		return self.dot_name2 is not None


def _parse_bin_header(field: str) -> typing.Optional[ParsedBinHeader]:
	"""
	Parse a binned header field into a ParsedBinHeader object.

	Return None if the field does not match the expected format (and thus no match).
	"""
	if (match := re.match(BINNED_HEADER_REGEX, field)) is not None:
		match_groups = match.groupdict()
		return ParsedBinHeader(
			original_field=field,
			measurement_type=match_groups["measurement_type"],
			dot_name=match_groups["dot_name"],
			summary_stat=match_groups["summary_stat"],
		)
	elif (
		pair_match := re.match(PAIR_MEASUREMENT_BINNED_HEADER_REGEX, field)
	) is not None:
		groups = pair_match.groupdict()
		cpsd_type = typing.cast(
			typing.Literal["correlation", "phase"], groups["cpsd_type"]
		)
		return ParsedBinHeader(
			original_field=field,
			measurement_type=groups["measurement_type"],
			dot_name=groups["dot_name"],
			dot_name2=groups["dot_name2"],
			cpsd_type=cpsd_type,
			summary_stat=groups["summary_stat"],
		)
	else:
		_logger.debug(f"Could not parse {field=}")
		return None


def read_bin_csv(
	csv_file: pathlib.Path,
) -> typing.Tuple[str, typing.Dict[str, typing.Any]]:

	measurement_type = None
	_logger.info(f"Assuming measurement type is {measurement_type} for now")
	try:
		with open(csv_file, "r", newline="") as file:
			reader = csv.DictReader(file)
			fields = reader.fieldnames

			if fields is None:
				raise ValueError(
					f"Really wanted our fields for file {file=} to be non-None, but they're None"
				)
			freq_field = fields[0]

			remaining_fields = fields[1:]
			_logger.debug(f"Going to read frequencies from {freq_field=}")

			parsed_headers = {}
			aggregated_dict: typing.Dict[str, typing.Any] = {
				RETURNED_FREQUENCIES_KEY: []
			}

			for field in remaining_fields:
				parsed_header = _parse_bin_header(field)
				if parsed_header is None:
					_logger.warning(f"Could not parse {field=}")
					continue
				parsed_headers[field] = parsed_header

				if parsed_header.dot_name not in aggregated_dict:
					aggregated_dict[parsed_header.dot_name] = {}

				if (
					parsed_header.summary_stat
					not in aggregated_dict[parsed_header.dot_name]
				):
					aggregated_dict[parsed_header.dot_name][
						parsed_header.summary_stat
					] = []

				if measurement_type is not None:
					if measurement_type != parsed_header.measurement_type:
						_logger.warning(
							f"Attempted to set already set measurement type {measurement_type}. Allowing the switch to {parsed_header.measurement_type}, but it's problematic"
						)
				measurement_type = parsed_header.measurement_type

			_logger.debug("finished parsing headers")
			_logger.debug("throwing away the measurement type for now")

			for row in reader:
				# _logger.debug(f"Got {row=}")
				aggregated_dict[RETURNED_FREQUENCIES_KEY].append(
					float(row[freq_field].strip())
				)
				for field, parsed_header in parsed_headers.items():
					value = float(row[field].strip())
					aggregated_dict[parsed_header.dot_name][
						parsed_header.summary_stat
					].append(value)

			if measurement_type is None:
				raise ValueError(
					f"For some reason {measurement_type=} is None? We want to know our measurement type."
				)
			return measurement_type, aggregated_dict
	except Exception as e:
		_logger.error(
			f"Had a bad time reading the binned data {csv_file}, sorry.", exc_info=e
		)
		raise e


@dataclasses.dataclass
class BinnedData:
	dots_dict: typing.Dict
	csv_dict: typing.Dict[str, typing.Any]
	measurement_type: str

	# we're ignoring stdevs for the current moment, as in the calculator single_dipole_matches.py script.
	def _dot_to_measurements(self, dot_name: str) -> MeasurementGroup:
		if dot_name not in self.dots_dict:
			raise KeyError(f"Could not find {dot_name=} in {self.dots_dict=}")
		if dot_name not in self.csv_dict:
			raise KeyError(f"Could not find {dot_name=} in {self.csv_dict=}")

		dot_r = self.dots_dict[dot_name]
		freqs = self.csv_dict[RETURNED_FREQUENCIES_KEY]
		vs = self.csv_dict[dot_name]["mean"]
		stdevs = self.csv_dict[dot_name]["stdev"]

		return MeasurementGroup(
			[
				Measurement(
					dot_measurement=pdme.measurement.DotMeasurement(f=f, v=v, r=dot_r),
					stdev=stdev,
				)
				for f, v, stdev in zip(freqs, vs, stdevs)
			]
		)

	def _dot_to_stdev(self, dot_name: str) -> typing.Sequence[float]:
		if dot_name not in self.dots_dict:
			raise KeyError(f"Could not find {dot_name=} in {self.dots_dict=}")
		if dot_name not in self.csv_dict:
			raise KeyError(f"Could not find {dot_name=} in {self.csv_dict=}")

		stdevs = self.csv_dict[dot_name]["stdev"]

		return stdevs

	def measurements(self, dot_names: typing.Sequence[str]) -> MeasurementGroup:
		_logger.debug(f"Constructing measurements for dots {dot_names=}")
		ret = MeasurementGroup([])
		_logger.debug
		for dot_name in dot_names:
			ret = ret.add(self._dot_to_measurements(dot_name))
		return ret

	def _cost_function(self, mg: MeasurementGroup):
		dot_measurements = [m.dot_measurement for m in mg.measurements]
		meas_array = numpy.array([m.v for m in dot_measurements])

		_logger.debug(f"Obtained {meas_array=}")

		inputs = [(m.dot_measurement.r, m.dot_measurement.f) for m in mg.measurements]
		input_array = pdme.measurement.input_types.dot_inputs_to_array(inputs)
		_logger.debug(f"Obtained {input_array=}")

		return CostFunction(self.measurement_type, input_array, meas_array)

	def _stdev_cost_function(
		self,
		mg: MeasurementGroup,
		use_log_noise: bool = False,
	):
		meas_array = numpy.array([m.dot_measurement.v for m in mg.measurements])
		stdev_array = numpy.array([m.stdev for m in mg.measurements])

		_logger.debug(f"Obtained {meas_array=}")

		inputs = [(m.dot_measurement.r, m.dot_measurement.f) for m in mg.measurements]
		input_array = pdme.measurement.input_types.dot_inputs_to_array(inputs)
		_logger.debug(f"Obtained {input_array=}")

		return StDevUsingCostFunction(
			self.measurement_type,
			input_array,
			meas_array,
			stdev_array,
			log_noise=use_log_noise,
		)

	def cost_function_filter(self, dot_names: typing.Sequence[str], target_cost: float):
		measurements = self.measurements(dot_names)
		cost_function = self._cost_function(measurements)
		return deepdog.direct_monte_carlo.cost_function_filter.CostFunctionTargetFilter(
			cost_function, target_cost
		)

	def stdev_cost_function_filter(
		self,
		dot_names: typing.Sequence[str],
		target_cost: float,
		use_log_noise: bool = False,
	):
		measurements = self.measurements(dot_names)
		cost_function = self._stdev_cost_function(measurements, use_log_noise)
		return deepdog.direct_monte_carlo.cost_function_filter.CostFunctionTargetFilter(
			cost_function, target_cost
		)


def read_dots_and_binned(json_file: pathlib.Path, csv_file: pathlib.Path) -> BinnedData:
	dots = read_dots_json(json_file)
	measurement_type, binned = read_bin_csv(csv_file)
	return BinnedData(
		measurement_type=measurement_type, dots_dict=dots, csv_dict=binned
	)
