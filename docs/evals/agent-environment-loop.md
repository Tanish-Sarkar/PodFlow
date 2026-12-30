# From Gymnasium steps to LLM rollouts

## Basic Usage — Gymnasium Documentation

The agent-environment loop in reinforcement learning involves the agent observing the environment, taking actions, and receiving rewards based on the environment's response, with the process repeating until an episode ends. [gym]

## The ultimate guide to RL environments: building and scaling them in the LLM era

The guide describes a tool-using LLM interacting with a sandbox over multiple turns. The environment provides feedback, the rollout collector gathers episodes, and the trainer uses them to update the policy. [guide]

## How the sources connect

Both examples use an action-and-feedback loop. A Gymnasium action advances a simulation step. In the guide’s LLM example, a tool call returns information the model can use on its next turn. [gym] [guide]

## Sources

- [gym] [Basic Usage — Gymnasium Documentation](https://gymnasium.farama.org/main/introduction/basic_usage/)
- [guide] [The ultimate guide to RL environments: building and scaling them in the LLM era](https://adithyask-rl-environments-guide.hf.space/)
