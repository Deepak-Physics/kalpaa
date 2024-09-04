import logging

import kalpa.stages.stage01
import kalpa.stages.stage02
import kalpa.stages.stage03
import kalpa.stages.stage04
import kalpa.common
import tantri.dipoles.types

import argparse

_logger = logging.getLogger(__name__)


class Runner:
	def __init__(self, config: kalpa.Config):
		self.config = config
		_logger.info(f"Initialising runner with {config=}")

	def run(self):
		_logger.info("*** Beginning Stage 01 ***")
		stage01 = kalpa.stages.stage01.Stage01Runner(self.config)
		stage01.run()

		_logger.info("*** Beginning Stage 02 ***")
		stage02 = kalpa.stages.stage02.Stage02Runner(self.config)
		stage02.run()

		_logger.info("*** Beginning Stage 03 ***")
		stage03 = kalpa.stages.stage03.Stage03Runner(self.config)
		stage03.run()

		_logger.info("*** Beginning Stage 04 ***")
		stage04 = kalpa.stages.stage04.Stage04Runner(self.config)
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
		kalpa.TantriConfig(12345, 50, 0.5, 100000),
		# kalpa.TantriConfig(1234, 50, 0.0005, 10000),
	]
	generation_config = kalpa.GenerationConfig(
		tantri_configs=tantri_configs,
		counts=[1],
		num_replicas=3,
		orientations=[tantri.dipoles.types.Orientation.XY],
		num_bin_time_series=25,
	)
	general_config = kalpa.GeneralConfig(
		measurement_type=kalpa.MeasurementTypeEnum.POTENTIAL
	)

	deepdog_config = kalpa.DeepdogConfig(
		costs_to_try=[10, 2, 1, 0.1],
		max_monte_carlo_cycles_steps=20,
	)

	config = kalpa.Config(
		generation_config=generation_config,
		general_config=general_config,
		deepdog_config=deepdog_config,
	)

	kalpa.common.set_up_logging(config, args.log_file)

	_logger.info(f"Got {config=}")
	runner = Runner(config)
	runner.run()


if __name__ == "__main__":
	main()
