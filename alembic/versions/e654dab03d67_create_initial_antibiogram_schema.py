"""create initial antibiogram schema

Revision ID: e654dab03d67
Revises:
Create Date: 2026-11-19 12:34:42.522001

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e654dab03d67'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'antibiotics',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('category', sa.String(length=50), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    with op.batch_alter_table('antibiotics', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_antibiotics_code'), ['code'], unique=True)

    op.create_table(
        'organisms',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('gram_stain', sa.String(length=30), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    with op.batch_alter_table('organisms', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_organisms_code'), ['code'], unique=True)

    op.create_table(
        'isolates',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('patient_code', sa.String(length=64), nullable=False),
        sa.Column('collection_date', sa.Date(), nullable=False),
        sa.Column('specimen_type', sa.String(length=50), nullable=False),
        sa.Column('facility_ward', sa.String(length=100), nullable=False),
        sa.Column('organism_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['organism_id'], ['organisms.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('isolates', schema=None) as batch_op:
        batch_op.create_index(
            'idx_isolate_dedup',
            ['patient_code', 'organism_id', 'collection_date'],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f('ix_isolates_collection_date'), ['collection_date'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_isolates_organism_id'), ['organism_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_isolates_patient_code'), ['patient_code'], unique=False
        )

    op.create_table(
        'susceptibility_results',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('isolate_id', sa.Integer(), nullable=False),
        sa.Column('antibiotic_id', sa.Integer(), nullable=False),
        sa.Column('interpretation', sa.String(length=1), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("interpretation IN ('S', 'I', 'R')", name='chk_valid_interpretation'),
        sa.ForeignKeyConstraint(['antibiotic_id'], ['antibiotics.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['isolate_id'], ['isolates.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('isolate_id', 'antibiotic_id', name='uq_isolate_antibiotic'),
    )
    with op.batch_alter_table('susceptibility_results', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_susceptibility_results_antibiotic_id'), ['antibiotic_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_susceptibility_results_isolate_id'), ['isolate_id'], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('susceptibility_results', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_susceptibility_results_isolate_id'))
        batch_op.drop_index(batch_op.f('ix_susceptibility_results_antibiotic_id'))

    op.drop_table('susceptibility_results')
    with op.batch_alter_table('isolates', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_isolates_patient_code'))
        batch_op.drop_index(batch_op.f('ix_isolates_organism_id'))
        batch_op.drop_index(batch_op.f('ix_isolates_collection_date'))
        batch_op.drop_index('idx_isolate_dedup')

    op.drop_table('isolates')
    with op.batch_alter_table('organisms', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_organisms_code'))

    op.drop_table('organisms')
    with op.batch_alter_table('antibiotics', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_antibiotics_code'))

    op.drop_table('antibiotics')
