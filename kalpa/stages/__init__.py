import logging

import single_dipole_4.stages.stage01
import single_dipole_4.stages.stage02
import single_dipole_4.stages.stage03
import single_dipole_4.stages.stage04
import single_dipole_4.common
import tantri.dipoles.types

import argparse

_logger = logging.getLogger(__name__)


class Runner:
	def __init__(self, config: single_dipole_4.Config):
		self.config = config
		_logger.info(f"Initialising runner with {config=}")

	def run(self):
		_logger.info("*** Beginning Stage 01 ***")
		stage01 = single_dipole_4.stages.stage01.Stage01Runner(self.config)
		stage01.run()

		_logger.info("*** Beginning Stage 02 ***")
		stage02 = single_dipole_4.stages.stage02.Stage02Runner(self.config)
		stage02.run()

		_logger.info("*** Beginning Stage 03 ***")
		stage03 = single_dipole_4.stages.stage03.Stage03Runner(self.config)
		stage03.run()

		_logger.info("*** Beginning Stage 04 ***")
		stage04 = single_dipole_4.stages.stage04.Stage04Runner(self.config)
		stage04.run()


def parse_args():

	parser = argparse.ArgumentParser(
		"Multistage Runner", formatter_class=argparse.ArgumentDefaultsHelpFormatter
	)

	parser.add_argument(
		"--log-file",
		type=str,
		help="A filename for logging to, if not provided will only log to stderr",
		default=None,
	)
	args = parser.parse_args()
	return args


def main():
	args = parse_args()

	tantri_configs = [
		single_dipole_4.TantriConfig(12345, 50, 0.5, 100000),
		# single_dipole_4.TantriConfig(1234, 50, 0.0005, 10000),
	]
	generation_config = single_dipole_4.GenerationConfig(
		tantri_configs=tantri_configs,
		counts=[1],
		num_replicas=3,
		orientations=[tantri.dipoles.types.Orientation.XY],
		num_bin_time_series=25,
	)
	general_config = single_dipole_4.GeneralConfig(
		measurement_type=single_dipole_4.MeasurementTypeEnum.POTENTIAL
	)

	deepdog_config = single_dipole_4.DeepdogConfig(
		costs_to_try=[10, 2, 1, 0.1],
		max_monte_carlo_cycles_steps=20,
	)

	config = single_dipole_4.Config(
		generation_config=generation_config,
		general_config=general_config,
		deepdog_config=deepdog_config,
	)

	single_dipole_4.common.set_up_logging(config, args.log_file)

	_logger.info(f"Got {config=}")
	runner = Runner(config)
	runner.run()


if __name__ == "__main__":
	main()
