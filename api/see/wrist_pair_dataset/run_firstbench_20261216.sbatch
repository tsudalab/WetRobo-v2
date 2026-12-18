#!/bin/bash
#SBATCH --job-name=wrist_distill
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=6
#SBATCH --mem=32G
#SBATCH --time=02:00:00
#SBATCH --output=%x-%j.log
cd ~/wetrobo/distill
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
~/miniconda3/envs/sam3/bin/python -u code/train_depth.py --pairs pairs_20261216.jsonl \
  --data data/20261216 --data ~/wetrobo-archive/firstbench/offload/hub-state/recordings/wrist_pairs/arm4_module2_d405/20261216 \
  --mounts code/mounts_firstbench_arm4_20261216_fitted.json --out runs/first --holdout-from 144500 --epochs 30
